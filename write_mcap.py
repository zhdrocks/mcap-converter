from utils.convert_to_ori import convert_to_ori
from mp42mcap import Mp4ToMcap
import sys


def run_conversion(input_mp4, input_pkl, metadata_json, arkit_jsonl_path, output_mcap):
    fixed_fps_input_mp4 = input_mp4.replace(".mp4", "fps_fixed.mp4")

    convert_to_ori(input_mp4, fixed_fps_input_mp4)

    Mp4ToMcap.convert(fixed_fps_input_mp4, input_pkl, metadata_json, output_mcap, arkit_jsonl_path)


if __name__ == "__main__":
    if len(sys.argv) < 5:
        print("Usage: python write_mcap.py <input_mp4> <input_pkl> <metadata_json> <arkit_jsonl_path> <output_mcap>")
        sys.exit(1)
    run_conversion(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])


