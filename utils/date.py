import datetime
from google.protobuf.timestamp_pb2 import Timestamp
def iso8601_to_pb_timestamp(iso_str):
    dt = datetime.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    ts = Timestamp()
    ts.FromDatetime(dt)
    return ts