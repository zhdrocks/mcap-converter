# Mcap conversion tool
This tool is developed for converting multiple processing flows of a video to an .mcap file
```
protoc --python_out=. protos/HandTracking.proto
python mcap_write.py data/camera_0_landmarks_filtered.json mcap/test0.mcap
```

to generate mcap with hand tracking data
```
python HT_mcap_write.py  hand_tracking_data/camera_0_landmarks_filtered.json mcap_result/handtracking_001.mcap
```

to extract metadata from raw json
```

```

force convert the video to original fps
```
# check the frame count
ffprobe -v error -select_streams v:0 -count_frames -show_entries stream=nb_read_frames -print_format csv <input>
# check the fps
ffprobe -v error -select_streams v:0 -show_entries stream=r_frame_rate -of default=noprint_wrappers=1:nokey=1 <input>
# force conversion to original fps
ffmpeg -i videos/camera_wide.mp4 -r 30 -y videos/camera_wide_30fps.mp4
```

Currently usage
```
python write_mcap.py session_20250708_120545_246165/raw_data/camera/camera_wide.mp4 hand_tracking_data/camera_wide_001.pkl metadata_output/metadata_001_output.json session_20250708_120545_246165/raw_data/world_tracking/arkit.jsonl mcap_result/test_0731_cali.mcap
```