import subprocess


def convert_to_ori(input_file, output_file):
    """
    Convert the video to original fps
    """
    # 1. get frame count
    frame_count = int(subprocess.check_output(
        f'ffprobe -v error -count_frames -select_streams v:0 '
        f'-show_entries stream=nb_read_frames -of default=nokey=1:noprint_wrappers=1 "{input_file}"', shell=True).decode().strip())

    # 2. get duration
    duration = float(subprocess.check_output(
        f'ffprobe -v error -select_streams v:0 '
        f'-show_entries stream=duration -of default=nokey=1:noprint_wrappers=1 "{input_file}"', shell=True).decode().strip())

    # 3. calculate fps
    fps = round(frame_count / duration, 2)
    print(f"Frames: {frame_count} | Duration: {duration}s | FPS: {fps}")

    # 4. modify meta
    command = f'ffmpeg -i {input_file} -r {fps} -y {output_file}'
    print(f"command: {command}")
    subprocess.run(
        command, shell=True, check=True)
    print(f"success: converted to original fps: {fps} fps")


if __name__ == "__main__":
    convert_to_ori("videos/camera_wide.mp4", "videos/camera_wide_fps_test.mp4")
