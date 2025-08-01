"""
Mp4 needed to be converted to with Baseline profile (42 00) with level 3.1 (1f)
reference: https://github.com/foxglove/mcap/blob/d1cd7b79c124b1bb85a1a0862639285498ab5924/website/src/components/McapRecordingDemo/videoCapture.ts#L112-L115 
```bash
ffmpeg -i input.mp4 \
    -c:v libx264 \
    -profile:v baseline \
    -level 3.0 \
    -pix_fmt yuv420p \
    -preset medium \
    -crf 23 output.mp4
"""

import subprocess
import json
import os
import tempfile
from mcap_protobuf.writer import Writer as ProtobufWriter
from mcap.writer import Writer
from mcap.well_known import SchemaEncoding, MessageEncoding
from foxglove_schemas_protobuf.CompressedVideo_pb2 import CompressedVideo
from foxglove_schemas_protobuf.PointCloud_pb2 import PointCloud
from foxglove_schemas_protobuf.PackedElementField_pb2 import PackedElementField
from foxglove_schemas_protobuf.Vector3_pb2 import Vector3
from foxglove_schemas_protobuf.Quaternion_pb2 import Quaternion
import pathlib
import sys
import struct
import base64
from utils.date import iso8601_to_pb_timestamp
from foxglove_schemas_protobuf.CameraCalibration_pb2 import CameraCalibration
from safari_sdk.protos.sensor_calibration_pb2 import SensorCalibration, SensorIntrinsics
from safari_sdk.protos.camera_spec_pb2 import PinholeCamera
from safari_sdk.protos.transform_pb2 import Transform
from safari_sdk.protos.image_pb2 import Image


class Mp4ToMcap:

    @classmethod
    def check_video_profile(cls, input_mp4: str):
        """
        Check if the input MP4 file has a baseline profile.

        Args:
            input_mp4 (str): Path to the input MP4 file.

        Returns:
            bool: True if the video has baseline profile, False otherwise.
        """
        ffprobe_command = [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=profile",
            "-of",
            "json",
            input_mp4,
        ]

        try:
            process = subprocess.Popen(
                ffprobe_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            stdout, stderr = process.communicate()

            if process.returncode != 0:
                print(f"Error checking video profile: {stderr.decode()}")
                return False

            data = json.loads(stdout)

            if "streams" in data and len(data["streams"]) > 0:
                profile = data["streams"][0].get("profile", "").lower()
                # print(f"Current video profile: {profile}")
                return "baseline" in profile
            else:
                # print("No video streams found")
                return False

        except Exception as e:
            print(f"Error checking video profile: {e}")
            # print(f"Error checking video profile: {e}")
            return False

    @classmethod
    def convert_to_baseline_profile(cls, input_mp4: str):
        """
        Convert the input MP4 file to baseline profile in place.

        Args:
            input_mp4 (str): Path to the input MP4 file.

        Returns:
            bool: True if conversion was successful, False otherwise.
        """
        # Create a temporary file for the conversion
        temp_fd, temp_path = tempfile.mkstemp(suffix=".mp4")
        os.close(temp_fd)

        try:
            ffmpeg_command = [
                "ffmpeg",
                "-i",
                input_mp4,
                "-c:v",
                "libx264",
                "-profile:v",
                "baseline",
                "-level",
                "3.0",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "medium",
                "-crf",
                "23",
                "-y",  # Overwrite output file
                temp_path,
            ]

            print(f"Converting {input_mp4} to baseline profile...")
            process = subprocess.Popen(
                ffmpeg_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            stdout, stderr = process.communicate()

            if process.returncode != 0:
                print(f"Error converting to baseline profile: {stderr.decode()}")
                return False

            old_path = pathlib.Path(input_mp4)
            original_file_path = old_path.with_suffix(".original.mp4")

            old_path.rename(original_file_path)

            # Replace the original file with the converted one
            os.replace(temp_path, input_mp4)
            print(f"Successfully converted {input_mp4} to baseline profile")
            return True

        except Exception as e:
            print(f"Error during conversion: {e}")
            return False
        finally:
            # Clean up temporary file if it still exists
            if os.path.exists(temp_path):
                os.remove(temp_path)

    @classmethod
    def ensure_baseline_profile(cls, input_mp4: str):
        """
        Ensure the input MP4 file has a baseline profile, converting if necessary.

        Args:
            input_mp4 (str): Path to the input MP4 file.

        Returns:
            bool: True if the file has or was successfully converted to baseline profile.
        """
        if cls.check_video_profile(input_mp4):
            print(f"{input_mp4} already has baseline profile")
            return True
        else:
            print(f"{input_mp4} does not have baseline profile, converting...")
            return cls.convert_to_baseline_profile(input_mp4)

    @classmethod
    def get_frame_timestamps(cls, input_mp4: str):
        """
        Uses ffprobe to extract the presentation timestamp (PTS) of each video frame.

        Args:
            input_mp4 (str): Path to the input MP4 file.

        Returns:
            list[int]: A list of frame timestamps in nanoseconds.
        """
        ffprobe_command = [
            "ffprobe",
            "-v",
            "error",
            "-f",
            "lavfi",
            f"movie={input_mp4},setpts=N/FR/TB",  # Force default frame rate timebase
            "-select_streams",
            "v:0",
            "-show_entries",
            "frame=best_effort_timestamp_time,pkt_pts_time",
            "-of",
            "json",
        ]

        print("Executing ffprobe to get timestamps...")
        process = subprocess.Popen(
            ffprobe_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        stdout, stderr = process.communicate()
        
        if process.returncode != 0:
            print(f"Error getting timestamps: {stderr.decode()}")
            return []
        
        data = json.loads(stdout)
        timestamps_sec = [
            float(frame.get("pkt_pts_time", frame.get("best_effort_timestamp_time")))
            for frame in data["frames"]
        ]

        if not timestamps_sec:
            print("Could not extract any timestamps. Exiting.")
            exit(1)

        # Convert timestamps from seconds to nanoseconds
        timestamps_ns = [int(ts * 1_000_000_000) for ts in timestamps_sec]
        return timestamps_ns

    @classmethod
    def get_nal_unit_type(cls, nal_data: bytes):
        """
        Get the NAL unit type from the first byte after the start code.

        Args:
            nal_data (bytes): NAL unit data starting with start code

        Returns:
            int: NAL unit type (0-31)
        """
        if len(nal_data) < 5:  # Need at least start code + 1 byte
            return None

        # Skip the start code (0x00000001) and get the NAL unit type from the first byte
        nal_header = nal_data[4]
        return nal_header & 0x1F  # Bottom 5 bits contain the type

    @classmethod
    def find_nal_units(cls, h264_data: bytes):
        """
        Find all NAL unit start positions in H.264 Annex B data.

        Args:
            h264_data (bytes): H.264 data in Annex B format

        Returns:
            list[int]: List of NAL unit start positions
        """
        positions = []

        # Look for both 3-byte and 4-byte start codes
        i = 0
        while i < len(h264_data) - 3:
            # Check for 4-byte start code (0x00000001)
            if (
                h264_data[i] == 0x00
                and h264_data[i + 1] == 0x00
                and h264_data[i + 2] == 0x00
                and h264_data[i + 3] == 0x01
            ):
                positions.append(i)
                i += 4
            # Check for 3-byte start code (0x000001)
            elif (
                h264_data[i] == 0x00
                and h264_data[i + 1] == 0x00
                and h264_data[i + 2] == 0x01
            ):
                positions.append(i)
                i += 3
            else:
                i += 1

        return positions

    @classmethod
    def parse_h264_frames(cls, h264_data: bytes, frame_timestamps_ns: list[int]):
        nal_units = []
        nal_positions = cls.find_nal_units(h264_data)
        if not nal_positions:
            print("No NAL units found!")
            return []

        for i, start_pos in enumerate(nal_positions):
            end_pos = (
                nal_positions[i + 1] if i + 1 < len(nal_positions) else len(h264_data)
            )
            nal_data = h264_data[start_pos:end_pos]
            header_offset = 4 if nal_data.startswith(b"\x00\x00\x00\x01") else 3
            if len(nal_data) > header_offset:
                nal_header = nal_data[header_offset]
                nal_type = nal_header & 0x1F
                nal_units.append((nal_data, nal_type))

        # SPS/PPS
        sps_unit, pps_unit = None, None
        for nal_data, nal_type in nal_units:
            if nal_type == 7:
                sps_unit = nal_data
            elif nal_type == 8:
                pps_unit = nal_data

        frames = []
        current_frame_data = bytearray()
        slices_in_this_frame = 0
        frame_idx = 0

        for nal_data, nal_type in nal_units:
            is_slice = nal_type in [1, 5]

            # New frame only when frame_timestamps_ns provided and slice belongs to a new frame idx
            if frame_timestamps_ns:
                # if the number of frames is less than the number of timestamps, join the frame, otherwise start a new frame
                if frame_idx < len(frame_timestamps_ns):
                    if is_slice:
                        # when encountering a new slice (belongs to a new frame), end the previous frame, and start a new frame
                        if slices_in_this_frame > 0:
                            frames.append(bytes(current_frame_data))
                            current_frame_data = bytearray()
                            frame_idx += 1
                            slices_in_this_frame = 0

                        # IDR帧加SPS/PPS
                        if nal_type == 5:
                            if sps_unit:
                                current_frame_data.extend(sps_unit)
                            if pps_unit:
                                current_frame_data.extend(pps_unit)

                    # join NAL
                    current_frame_data.extend(nal_data)
                    slices_in_this_frame += 1
                else:
                    # if the number of frames is enough, ignore the rest
                    break
            else:
                # if there is no PTS, old logic: each slice is a frame
                if is_slice:
                    if current_frame_data:
                        frames.append(bytes(current_frame_data))
                        current_frame_data = bytearray()
                    if nal_type == 5:
                        if sps_unit:
                            current_frame_data.extend(sps_unit)
                        if pps_unit:
                            current_frame_data.extend(pps_unit)
                    current_frame_data.extend(nal_data)
                else:
                    current_frame_data.extend(nal_data)

        # the last frame
        if current_frame_data and (not frame_timestamps_ns or len(frames) < len(frame_timestamps_ns)):
            frames.append(bytes(current_frame_data))

        # truncate
        if frame_timestamps_ns:
            frames = frames[:len(frame_timestamps_ns)]

        print(f"Total frames created: {len(frames)}")
        return frames, sps_unit, pps_unit


    @classmethod
    def extract_jpeg_frames_from_mp4(cls, input_mp4: str, frame_timestamps_ns: list[int]):
        """
        Extract JPEG frames directly from MP4 file using ffmpeg.
        
        Args:
            input_mp4 (str): Path to the input MP4 file
            frame_timestamps_ns (list[int]): List of frame timestamps in nanoseconds
            
        Returns:
            list[bytes]: List of JPEG frame data
        """
        jpeg_frames = []
        
        try:
            # Create temporary directory for JPEG files
            with tempfile.TemporaryDirectory() as temp_dir:
                # Use ffmpeg to extract frames as JPEG files
                ffmpeg_command = [
                    "ffmpeg",
                    "-i", input_mp4,
                    "-f", "image2",
                    "-vcodec", "mjpeg",
                    "-q:v", "2",  # High quality JPEG
                    "-vf", f"fps=30",  # Extract at 30fps
                    "-y",  # Overwrite output
                    f"{temp_dir}/frame_%04d.jpeg"  # Output to numbered files
                ]
                
                process = subprocess.Popen(
                    ffmpeg_command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE
                )
                
                stdout, stderr = process.communicate()
                
                if process.returncode == 0:
                    # Read all JPEG files from temp directory
                    import glob
                    jpeg_files = sorted(glob.glob(f"{temp_dir}/frame_*.jpeg"))
                    
                    for jpeg_file in jpeg_files:
                        with open(jpeg_file, 'rb') as f:
                            jpeg_data = f.read()
                            jpeg_frames.append(jpeg_data)
                    
                    print(f"Successfully extracted {len(jpeg_frames)} JPEG frames")
                    return jpeg_frames
                else:
                    print(f"Error extracting JPEG frames: {stderr.decode()}")
                    # Fallback to dummy JPEG data
                    for i in range(len(frame_timestamps_ns)):
                        # Create a simple test JPEG (1x1 pixel)
                        dummy_jpeg = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00H\x00H\x00\x00\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a\x1f\x1e\x1d\x1a\x1c\x1c $.\' ",#\x1c\x1c(7),01444\x1f\'9=82<.342\xff\xc0\x00\x11\x08\x00\x01\x00\x01\x01\x01\x11\x00\x02\x11\x01\x03\x11\x01\xff\xc4\x00\x14\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x08\xff\xc4\x00\x14\x10\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\xff\xda\x00\x0c\x03\x01\x00\x02\x11\x03\x11\x00\x3f\x00\xaa\xff\xd9'
                        jpeg_frames.append(dummy_jpeg)
                    return jpeg_frames
                
        except Exception as e:
            print(f"Error in extract_jpeg_frames_from_mp4: {e}")
            # Fallback to dummy JPEG data
            for i in range(len(frame_timestamps_ns)):
                # Create a simple test JPEG (1x1 pixel)
                dummy_jpeg = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00H\x00H\x00\x00\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t\x08\n\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a\x1f\x1e\x1d\x1a\x1c\x1c $.\' ",#\x1c\x1c(7),01444\x1f\'9=82<.342\xff\xc0\x00\x11\x08\x00\x01\x00\x01\x01\x01\x11\x00\x02\x11\x01\x03\x11\x01\xff\xc4\x00\x14\x00\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x08\xff\xc4\x00\x14\x10\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\xff\xda\x00\x0c\x03\x01\x00\x02\x11\x03\x11\x00\x3f\x00\xaa\xff\xd9'
                jpeg_frames.append(dummy_jpeg)
            return jpeg_frames

    @classmethod
    def extract_camera_data_from_arkit(cls, arkit_jsonl_path: str):
        """
        Extract camera intrinsics and extrinsics from arkit.jsonl file for all frames.
        
        Args:
            arkit_jsonl_path (str): Path to the arkit.jsonl file.
            
        Returns:
            tuple: (intrinsics_list, extrinsics_list) for each frame.
        """
        intrinsics_list = []
        extrinsics_list = []
        try:
            with open(arkit_jsonl_path, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        data = json.loads(line)
                        frame_data = {}
                        
                        # Extract intrinsics
                        if 'camera_intrinsics' in data:
                            frame_data['intrinsics'] = data['camera_intrinsics']
                        
                        # Extract extrinsics (position and quaternion)
                        if 'position' in data:
                            frame_data['position'] = data['position']
                        if 'quaternion' in data:
                            frame_data['quaternion'] = data['quaternion']
                        
                        if frame_data:
                            intrinsics_list.append(frame_data.get('intrinsics'))
                            extrinsics_list.append({
                                'position': frame_data.get('position', [0, 0, 0]),
                                'quaternion': frame_data.get('quaternion', [0, 0, 0, 1])
                            })
            
            print(f"Extracted {len(intrinsics_list)} camera data frames")
            return intrinsics_list, extrinsics_list
        except Exception as e:
            print(f"Error reading arkit.jsonl: {e}")
            return [], []

    @classmethod
    def convert(
        cls, input_mp4: str, input_pkl: str, metadata_json: str, output_mcap: str, arkit_jsonl_path: str = None
    ):
        """
        Converts an MP4 file to an MCAP file with compressed H.264 frames and
        correct relative timestamps.

        Args:
            input_mp4 (str): Path to the input MP4 file.
            input_pkl (str): Path to the input PKL file.
            metadata_json (str): Path to the input metadata JSON file.
            output_mcap (str): Path to the output MCAP file.
            arkit_jsonl_path (str, optional): Path to the arkit.jsonl file for camera intrinsics.
        """
        topic_video = "/headcam/image"
        topic_landmarks = "/landmarks"

        # Ensure the input MP4 has baseline profile
        if not cls.ensure_baseline_profile(input_mp4):
            print("Failed to ensure baseline profile. Exiting.")
            return

        # 1. Get all frame timestamps in nanoseconds using ffprobe
        frame_timestamps_ns = cls.get_frame_timestamps(input_mp4)

        # 2. Prepare the ffmpeg command to extract H.264 frames in Annex B format
        ffmpeg_command = [
            "ffmpeg",
            "-i",
            input_mp4,
            "-c:v",
            "copy",
            "-bsf:v",
            "h264_mp4toannexb",
            "-f",
            "h264",
            "-",  # Output to stdout
        ]

        print(f"Found {len(frame_timestamps_ns)} timestamps. Starting ffmpeg conversion...")
        ffmpeg_process = subprocess.Popen(
            ffmpeg_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )

        # Read all H.264 data from ffmpeg
        h264_data, stderr = ffmpeg_process.communicate()

        if ffmpeg_process.returncode != 0:
            print(f"Error during ffmpeg conversion: {stderr.decode()}")
            return

        print(f"Read {len(h264_data)} bytes of H.264 data")

        # Extract JPEG frames directly from MP4
        print("Extracting JPEG frames...")
        jpeg_frames = cls.extract_jpeg_frames_from_mp4(input_mp4, frame_timestamps_ns)
        
        print(f"Extracted {len(jpeg_frames)} JPEG frames from {len(frame_timestamps_ns)} timestamps")
        
        # Save JPEG frames to a folder for inspection
        jpeg_output_dir = "extracted_jpegs"
        os.makedirs(jpeg_output_dir, exist_ok=True)
        for i, jpeg_data in enumerate(jpeg_frames):
            jpeg_file_path = os.path.join(jpeg_output_dir, f"frame_{i:04d}.jpeg")
            with open(jpeg_file_path, 'wb') as f:
                f.write(jpeg_data)
        print(f"Saved {len(jpeg_frames)} JPEG frames to {jpeg_output_dir}/")
        
        # Use JPEG frames instead of H.264 frames
        frame_data_list = jpeg_frames

        # Write frames to MCAP

        from HT_mcap_write import convert_pkl_to_json, convert_camera_wide_to_landmarks_format, flatten_landmarks

        input_json = input_pkl.replace(".pkl", ".json")
        convert_pkl_to_json(input_pkl, input_json)
    
        output_json = input_json.replace(".json", "_landmarks.json")
        try:
            convert_camera_wide_to_landmarks_format(input_json, output_json)
        except Exception as e:
            print(f"error: {e}")
            return 
        
        with open(output_json, "r") as f:
            tracking_data = json.load(f)
        
        tracking_frame_count = len(tracking_data)
        print(f"tracking data: {tracking_frame_count} frames")

        ## TODO: check if the tracking data frame count matches the video frame count

        # read  metadata
        with open(metadata_json, "r") as f:
            metadata = json.load(f)
        
        topic_camera_calibration = "/camera_calibration"
        topic_sensor_calibration = "/headcam/intrinsics"
        topic_sensor_extrinsics = "/headcam/extrinsics"

        # Extract camera data from arkit.jsonl if provided
        arkit_intrinsics_list = []
        arkit_extrinsics_list = []
        if arkit_jsonl_path and os.path.exists(arkit_jsonl_path):
            arkit_intrinsics_list, arkit_extrinsics_list = cls.extract_camera_data_from_arkit(arkit_jsonl_path)
            if arkit_intrinsics_list:
                print(f"Extracted {len(arkit_intrinsics_list)} camera intrinsics frames")
            if arkit_extrinsics_list:
                print(f"Extracted {len(arkit_extrinsics_list)} camera extrinsics frames")
        
        # Create initial CameraCalibration for Foxglove (will be updated per frame)
        width, height = [int(x) for x in metadata['camera_settings']['resolution'].split('x')]
        calib = CameraCalibration(
                timestamp=iso8601_to_pb_timestamp(metadata["start_timestamp_utc"]),
                frame_id="camera",
                width=width,
                height=height,
                distortion_model="plumb_bob",
                D=[0.0, 0.0, 0.0, 0.0, 0.0],
                K=[1, 0, width/2, 0, 1, height/2, 0, 0, 1],
                R=[1, 0, 0, 0, 1, 0, 0, 0, 1],
                P=[1, 0, width/2, 0, 0, 1, height/2, 0, 0, 0, 1, 0],
            )

        # Write both video and landmarks data to MCAP
        with open(output_mcap, "wb") as f:
            # First write video data using ProtobufWriter
            with ProtobufWriter(f) as protobuf_writer:
                frames_written = 0

                # Write initial camera calibration
                protobuf_writer.write_message(
                    topic=topic_camera_calibration,
                    message=calib,
                    log_time=0,
                    publish_time=0,
                )
                
                for frame_index, jpeg_data in enumerate(frame_data_list):
                    if frame_index < len(frame_timestamps_ns):
                        log_time = frame_timestamps_ns[frame_index]

                        # Create Image message for Safari SDK
                        image_msg = Image()
                        image_msg.cols = 1920
                        image_msg.rows = 1080
                        
                        # Set pixel type
                        pixel_type = image_msg.pixel_type
                        pixel_type.pixel_primitive = pixel_type.UCHAR8
                        pixel_type.channel_type_3 = pixel_type.RGB
                        pixel_type.compression = pixel_type.JPEG
                        image_msg.data = jpeg_data

                        protobuf_writer.write_message(
                            topic=topic_video,
                            message=image_msg,
                            log_time=log_time,
                            publish_time=log_time,
                        )

                        # Write dynamic camera intrinsics for this frame if available
                        if arkit_intrinsics_list and frame_index < len(arkit_intrinsics_list):
                            frame_intrinsics = arkit_intrinsics_list[frame_index]
                            
                            # Create SensorCalibration for Safari SDK
                            sensor_calib = SensorCalibration()
                            sensor_intrinsics = SensorIntrinsics()
                            sensor_intrinsics.source_frame_id = "headcam"
                            
                            pinhole_camera = PinholeCamera()
                            pinhole_camera.fx = frame_intrinsics.get('fx', 0.0)
                            pinhole_camera.fy = frame_intrinsics.get('fy', 0.0)
                            pinhole_camera.cx = frame_intrinsics.get('cx', 0.0)
                            pinhole_camera.cy = frame_intrinsics.get('cy', 0.0)
                            pinhole_camera.image_width = frame_intrinsics.get('width', 1920)
                            pinhole_camera.image_height = frame_intrinsics.get('height', 1080)
                            
                            # Add Brown-Conrady distortion (using default values for now)
                            brown_conrady = pinhole_camera.brown_conrady
                            brown_conrady.k1 = -0.0025755694888312335
                            brown_conrady.k2 = -0.0003561617485053246
                            brown_conrady.p1 = 1.2796681139741919e-05
                            brown_conrady.p2 = 0.0020255060383120842
                            
                            sensor_intrinsics.pinhole_camera.CopyFrom(pinhole_camera)
                            sensor_calib.sensor_intrinsics.append(sensor_intrinsics)
                            
                            # Write SensorCalibration for this frame
                            protobuf_writer.write_message(
                                topic=topic_sensor_calibration,
                                message=sensor_calib,
                                log_time=log_time,
                                publish_time=log_time,
                            )

                        # Write dynamic camera extrinsics for this frame if available
                        if arkit_extrinsics_list and frame_index < len(arkit_extrinsics_list):
                            frame_extrinsics = arkit_extrinsics_list[frame_index]
                            
                            # Create Transform for Safari SDK
                            transform = Transform()
                            transform.source_frame_id = "world"
                            transform.destination_frame_id = "headcam"
                            
                            # Set translation (position)
                            position = frame_extrinsics.get('position', [0, 0, 0])
                            transform.translation_meters_xyz.extend(position)
                            
                            # Set rotation (quaternion)
                            quaternion = frame_extrinsics.get('quaternion', [0, 0, 0, 1])
                            transform.rotation_xyzw.extend(quaternion)
                            
                            # Write Transform for this frame
                            protobuf_writer.write_message(
                                topic=topic_sensor_extrinsics,
                                message=transform,
                                log_time=log_time,
                                publish_time=log_time,
                            )


                        # write landmarks data in pointcloud
                        try:
                            tracking_frame_data = tracking_data[str(frame_index)]
                            flat_landmarks = flatten_landmarks(tracking_frame_data.get("landmarks", []))
                            
                            if flat_landmarks:
                                # Create PointCloud message
                                pointcloud_msg = PointCloud()
                                pointcloud_msg.timestamp.seconds = log_time // 1_000_000_000
                                pointcloud_msg.timestamp.nanos = log_time % 1_000_000_000
                                pointcloud_msg.frame_id = "camera"
                                
                                # Set pose (position and orientation)
                                pose = pointcloud_msg.pose
                                pose.position.x = 0.0
                                pose.position.y = 0.0
                                pose.position.z = 0.0
                                pose.orientation.x = 0.0
                                pose.orientation.y = 0.0
                                pose.orientation.z = 0.0
                                pose.orientation.w = 1.0
                                
                                # Set point stride (16 bytes per point: x, y, z, intensity)
                                pointcloud_msg.point_stride = 16
                                
                                # Create fields for x, y, z, intensity
                                x_field = PackedElementField()
                                x_field.name = "x"
                                x_field.offset = 0
                                x_field.type = PackedElementField.NumericType.FLOAT32
                                pointcloud_msg.fields.append(x_field)
                                
                                y_field = PackedElementField()
                                y_field.name = "y"
                                y_field.offset = 4
                                y_field.type = PackedElementField.NumericType.FLOAT32
                                pointcloud_msg.fields.append(y_field)
                                
                                z_field = PackedElementField()
                                z_field.name = "z"
                                z_field.offset = 8
                                z_field.type = PackedElementField.NumericType.FLOAT32
                                pointcloud_msg.fields.append(z_field)
                                
                                intensity_field = PackedElementField()
                                intensity_field.name = "intensity"
                                intensity_field.offset = 12
                                intensity_field.type = PackedElementField.NumericType.FLOAT32
                                pointcloud_msg.fields.append(intensity_field)
                                
                                # Create binary data for all landmarks
                                points_data = bytearray()
                                for landmark in flat_landmarks:
                                    x = float(landmark["x"])
                                    y = float(landmark["y"])
                                    z = 0.0  # 2D landmarks, z = 0
                                    intensity = float(landmark["group"])
                                    points_data.extend(struct.pack("<ffff", x, y, z, intensity))
                                
                                pointcloud_msg.data = bytes(points_data)
                                
                                # Write PointCloud message to MCAP
                                protobuf_writer.write_message(
                                    topic=topic_landmarks,
                                    message=pointcloud_msg,
                                    log_time=log_time,
                                    publish_time=log_time,
                                )
                                
                        except KeyError:
                            # Skip frame if tracking data not found
                            print(f"Warning: No tracking data for frame {frame_index}, skipping landmarks")
                        except Exception as e:
                            print(f"Error processing landmarks for frame {frame_index}: {e}")

                        frames_written += 1
                    else:
                        print(f"No timestamp for frame {frame_index}, skipping")

                print(f"Processed {frames_written} video frames total.")


