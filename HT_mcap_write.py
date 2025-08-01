import json
import time
import struct
import base64
from mcap.writer import Writer
from mcap.well_known import SchemaEncoding, MessageEncoding
from json_tricks import dump 
import pickle
import re
import os
import cv2
import numpy as np
from typing import Dict, List, Any

def convert_pkl_to_json(pkl_file, json_file):
    with open(pkl_file, "rb") as f:
        data = pickle.load(f)
    with open(json_file, "w", encoding="utf-8") as f:
        dump(data, f, indent=4, ensure_ascii=False)

def extract_frame_number(filename: str) -> int:
    match = re.search(r'(\d+)\.jpg$', filename)
    if match:
        return int(match.group(1))
    return 0

def convert_landmarks_format(extra_data):
    if not extra_data or not isinstance(extra_data, list):
        return []
    
    if len(extra_data) == 0 or not isinstance(extra_data[0], list):
        return []
    
    landmarks = []
    
    for point in extra_data[0]:
        if isinstance(point, list) and len(point) >= 2:
            try:
                x = float(point[0])
                y = float(point[1])
                landmarks.append([x, y])
            except (ValueError, TypeError, IndexError):
                continue
        elif not isinstance(point, list):
            continue
    
    return [landmarks] if landmarks else None

def convert_camera_wide_to_landmarks_format(input_file: str, output_file: str):

    with open(input_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    print(f"input file: {input_file}, {len(data)} frames")
    
    converted_data = {}
    
    for filename, frame_data in data.items():
        frame_idx = extract_frame_number(filename)
        
        landmarks = []
        if 'extra_data' in frame_data and frame_data['extra_data']:
            landmarks = convert_landmarks_format(frame_data['extra_data'])
        
        converted_data[str(frame_idx)] = {
            "frame_idx": frame_idx,
            "landmarks": landmarks
        }
    
    print(f"converted {len(converted_data)} frames")
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(converted_data, f, ensure_ascii=False, indent=2)
    
    

def flatten_landmarks(landmarks):
    flat = []
    
    if not landmarks or not isinstance(landmarks, list):
        return flat
    
    for group_idx, lm_group in enumerate(landmarks):
        if not isinstance(lm_group, list):
            continue
            
        for lm in lm_group:
            if isinstance(lm, list) and len(lm) >= 2:
                try:
                    x = float(lm[0])
                    y = float(lm[1])
                    flat.append({"x": x, "y": y, "group": group_idx})
                except (ValueError, TypeError, IndexError):
                    continue
            elif not isinstance(lm, list):
                continue
    
    return flat

def landmarks_to_pointcloud_msg(landmarks, frame_id="lidar"):
    points = bytearray()
    for lm in landmarks:
        x = float(lm["x"])
        y = float(lm["y"])
        z = 0.0  
        intensity = float(lm["group"])
        points.extend(struct.pack("<ffff", x, y, z, intensity))
    return {
        "frame_id": frame_id,
        "pose": {
            "position": {"x": 0, "y": 0, "z": 0},
            "orientation": {"x": 0, "y": 0, "z": 0, "w": 1},
        },
        "fields": [
            {"name": "x", "offset": 0, "type": 7},
            {"name": "y", "offset": 4, "type": 7},
            {"name": "z", "offset": 8, "type": 7},
            {"name": "intensity", "offset": 12, "type": 7}
        ],
        "point_stride": 16,
        "data": base64.b64encode(points).decode("utf-8"),
    }

def write_landmarks_pointcloud_mcap(input_pkl, output_mcap, schema_file="PointCloud.json"):

    if not os.path.exists(input_pkl):
        print(f"input file {input_pkl} not found")
        return  
    
    input_json = input_pkl.replace(".pkl", ".json")
    convert_pkl_to_json(input_pkl, input_json)

    output_json = input_json.replace(".json", "_landmarks.json")

    try:
        convert_camera_wide_to_landmarks_format(input_json, output_json)
    except Exception as e:
        print(f"error: {e}")

    with open(output_json, "r") as f:
        data = json.load(f)

    with open(schema_file, "rb") as sf:
        schema = sf.read()

    sorted_keys = sorted(data.keys(), key=lambda k: int(k))
    frames = [data[k] for k in sorted_keys]

    with open(output_mcap, "wb") as f:
        writer = Writer(f)
        writer.start()
        schema_id = writer.register_schema(
            name="foxglove.PointCloud",
            encoding=SchemaEncoding.JSONSchema,
            data=schema
        )
        channel_id = writer.register_channel(
            topic="landmarks_pointcloud",
            message_encoding=MessageEncoding.JSON,
            schema_id=schema_id
        )

        base_time_ns = int(time.time() * 1e9)
        for i, frame in enumerate(frames):
            flat_landmarks = flatten_landmarks(frame.get("landmarks", []))
            if not flat_landmarks:
                continue
            msg = landmarks_to_pointcloud_msg(flat_landmarks, frame_id="map")
            log_time = base_time_ns + i * 33_333_333  # ~30 FPS
            writer.add_message(
                channel_id=channel_id,
                log_time=log_time,
                data=json.dumps(msg).encode("utf-8"),
                publish_time=log_time,
            )
        writer.finish()

    print(f"Wrote {len(frames)} frames to {output_mcap}")

def write_video_and_tracking_mcap(video_path, input_pkl, output_mcap, pointcloud_schema="PointCloud.json", video_schema="VideoFrame.json"):

    if not os.path.exists(video_path):
        print(f"error: video file {video_path} not found")
        return
    
    if not os.path.exists(input_pkl):
        print(f"error: tracking data file {input_pkl} not found")
        return
    
    # open video file
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"error: cannot open video file {video_path}")
        return
    
    # get video info
    video_frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    
    print(f"video info: {video_frame_count} frames, {fps:.2f} FPS, {width}x{height}")
    
    # process tracking data
    input_json = input_pkl.replace(".pkl", ".json")
    convert_pkl_to_json(input_pkl, input_json)
    
    output_json = input_json.replace(".json", "_landmarks.json")
    try:
        convert_camera_wide_to_landmarks_format(input_json, output_json)
    except Exception as e:
        print(f"error: {e}")
        cap.release()
        return
    
    with open(output_json, "r") as f:
        tracking_data = json.load(f)
    
    # check if frame count matches
    tracking_frame_count = len(tracking_data)
    print(f"tracking data: {tracking_frame_count} frames")
    
    if video_frame_count != tracking_frame_count:
        print(f"warning: video frame count ({video_frame_count}) does not match tracking data frame count ({tracking_frame_count})")
        frame_count = min(video_frame_count, tracking_frame_count)
    else:
        frame_count = video_frame_count
    
    # read schema file
    with open(pointcloud_schema, "rb") as sf:
        pointcloud_schema_data = sf.read()
    
    with open(video_schema, "rb") as sf:
        video_schema_data = sf.read()
    
    # write mcap file
    with open(output_mcap, "wb") as f:
        writer = Writer(f)
        writer.start()
        
        # register pointcloud schema and channel
        pointcloud_schema_id = writer.register_schema(
            name="foxglove.PointCloud",
            encoding=SchemaEncoding.JSONSchema,
            data=pointcloud_schema_data
        )
        pointcloud_channel_id = writer.register_channel(
            topic="landmarks_pointcloud",
            message_encoding=MessageEncoding.JSON,
            schema_id=pointcloud_schema_id
        )
        
        # register video schema and channel
        video_schema_id = writer.register_schema(
            name="foxglove.CompressedImage",
            encoding=SchemaEncoding.JSONSchema,
            data=video_schema_data
        )
        video_channel_id = writer.register_channel(
            topic="video_frames",
            message_encoding=MessageEncoding.JSON,
            schema_id=video_schema_id
        )
        
        # set time base
        base_time_ns = int(time.time() * 1e9)
        frame_interval_ns = int(1e9 / fps) if fps > 0 else 33_333_333  # default 30FPS
        
        sorted_keys = sorted(tracking_data.keys(), key=lambda k: int(k))
        
        for i, frame_idx_str in enumerate(sorted_keys):
            if i >= frame_count:
                break
                
            # calculate timestamp
            log_time = base_time_ns + i * frame_interval_ns
            
            # read video frame
            ret, frame = cap.read()
            if not ret:
                print(f"warning: cannot read frame {i} of video")
                continue
            
            # compress video frame to JPEG
            _, jpeg_data = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            jpeg_bytes = jpeg_data.tobytes()
            
            # create video frame message
            video_msg = {
                "timestamp": log_time,
                "frame_id": "camera",
                "format": "jpeg",
                "data": base64.b64encode(jpeg_bytes).decode("utf-8")
            }
            
            # write video frame
            writer.add_message(
                channel_id=video_channel_id,
                log_time=log_time,
                data=json.dumps(video_msg).encode("utf-8"),
                publish_time=log_time
            )
            
            # process tracking data
            frame_data = tracking_data[frame_idx_str]
            flat_landmarks = flatten_landmarks(frame_data.get("landmarks", []))
            
            if flat_landmarks:
                pointcloud_msg = landmarks_to_pointcloud_msg(flat_landmarks, frame_id="map")
                
                # write pointcloud data
                writer.add_message(
                    channel_id=pointcloud_channel_id,
                    log_time=log_time,
                    data=json.dumps(pointcloud_msg).encode("utf-8"),
                    publish_time=log_time
                )
            
            if i % 50 == 0:
                print(f"processing progress: {i}/{frame_count} frames")
        
        writer.finish()
    
    cap.release()
    print(f"success: wrote {frame_count} frames to {output_mcap}")

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("usage:")
        print("  only tracking data: python HT_mcap_write.py <pkl file> <output mcap file> [PointCloud.json]")
        print("  video + tracking: python HT_mcap_write.py --video <video file> <pkl file> <output mcap file> [PointCloud.json] [VideoFrame.json]")
        print("")
        print("examples:")
        print("  python HT_mcap_write.py hand_tracking_data/camera_wide.pkl mcap_result/output.mcap PointCloud.json VideoFrame.json")
        print("  python HT_mcap_write.py --video video.mp4 hand_tracking_data/camera_wide.pkl mcap_result/output.mcap")
    else:
        if sys.argv[1] == "--video":
            # video + tracking data mode
            if len(sys.argv) < 5:
                print("error: video mode needs at least 4 arguments")
                print("usage: python HT_mcap_write.py --video <video file> <pkl file> <output mcap file> [PointCloud.json] [VideoFrame.json]")
            else:
                video_path = sys.argv[2]
                pkl_file = sys.argv[3]
                output_mcap = sys.argv[4]
                pointcloud_schema = sys.argv[5] if len(sys.argv) > 5 else "PointCloud.json"
                video_schema = sys.argv[6] if len(sys.argv) > 6 else "VideoFrame.json"
                
                print(f"video_path: {video_path}, pkl_file: {pkl_file}, output_mcap: {output_mcap}, pointcloud_schema: {pointcloud_schema}, video_schema: {video_schema}")
                
                write_video_and_tracking_mcap(video_path, pkl_file, output_mcap, pointcloud_schema, video_schema)
        else:
            # only tracking data mode
            pkl_file = sys.argv[1]
            output_mcap = sys.argv[2]
            schema_file = sys.argv[3] if len(sys.argv) > 3 else "PointCloud.json"
            write_landmarks_pointcloud_mcap(pkl_file, output_mcap, schema_file)
