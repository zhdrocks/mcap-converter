import json
import sys
    
def extract_metadata(input_file, output_file):
    with open(input_file, 'r') as f:
        original_metadata = json.load(f)

    camera_raw = original_metadata.get("camera_settings", {})

    metadata = {
    "session_id": original_metadata["session_id"],
    "start_timestamp_utc": original_metadata["start_time_utc_iso8601"],
    "end_timestamp_utc": original_metadata["end_time_utc_iso8601"],
    "task_info": {
        "description": original_metadata["task_info"]["description"],
        "scene": original_metadata["task_info"]["scene"]
    },
    "camera_settings": {
        "resolution": original_metadata["camera_settings"]["resolution"],
        "exposure_duration": original_metadata["camera_settings"]["exposure_duration"],
        "iso": original_metadata["camera_settings"]["iso"],
        "fps_nominal": original_metadata["camera_settings"]["fps"],
    },
    "device_info": {
        "model": original_metadata["device_info"]["model"],
        "os_version": original_metadata["device_info"]["os_version"],
        "app_version": original_metadata["device_info"]["app_version"]
    },
    "is_ultra_wide": original_metadata["camera_settings"]["is_ultra_wide"]
}
    if original_metadata["camera_settings"]["is_ultra_wide"]:
        # --- Camera settings transformation ---
        
        intrinsics_data = camera_raw.get("intrinsics", {}).get("data", {})

        # Get fx, fy, cx, cy, width, height
        fx = intrinsics_data.get("fx")
        fy = intrinsics_data.get("fy")
        cx = intrinsics_data.get("cx")
        cy = intrinsics_data.get("cy")
        width = intrinsics_data.get("width")
        height = intrinsics_data.get("height")

        if fx and fy and cx and cy:
            intrinsic_matrix = [
                round(fx, 2), 0.0, round(cx, 2),
                0.0, round(fy, 2), round(cy, 2),
                0.0, 0.0, 1.0
            ]
        else:
            intrinsic_matrix = None


        metadata["camera_settings"]["intrinsic_matrix"] = intrinsic_matrix
    else:
        metadata["camera_settings"]["intrinsic_matrix"] = None
    
    if original_metadata["camera_settings"]["is_ultra_wide"]:
        metadata["imu"] = original_metadata["imu"]
    else:
        metadata["imu"] = None

    with open(output_file, 'w') as f:
        json.dump(metadata, f, indent=4)

if __name__ == "__main__":
    input_file = sys.argv[1]
    output_file = sys.argv[2]
    extract_metadata(input_file, output_file)