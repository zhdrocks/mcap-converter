import json
from mcap.writer import Writer
from mcap.well_known import SchemaEncoding, MessageEncoding
import os
import time

with open("VideoMetadata.json", "rb") as f:
    json_schema = f.read()

with open(os.path.join("metadata_output", "metadata_output_001.json"), "r") as f:
    metadata = json.load(f)

with open("video_metadata.mcap", "wb") as f:
    writer = Writer(f)
    writer.start()
    schema_id = writer.register_schema(
        name="VideoMetadata",
        encoding= SchemaEncoding.JSONSchema,
        data=json_schema
    )
    channel_id = writer.register_channel(
        topic="metadata",
        message_encoding=MessageEncoding.JSON,
        schema_id=schema_id
    )
    current_time = int(time.time() * 1e9)
    writer.add_message(
        channel_id=channel_id,
        log_time=current_time,
        data=json.dumps(metadata).encode("utf-8"),
        publish_time=current_time
    )
    writer.finish()
