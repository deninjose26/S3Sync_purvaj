# cloud/s3_handler.py

import os
import boto3
from boto3.s3.transfer import TransferConfig
from dotenv import load_dotenv

# Ensure .env is located whether running from source or from a PyInstaller bundle
import sys, pathlib

if getattr(sys, 'frozen', False):  # running in a PyInstaller bundle
    bundle_dir = pathlib.Path(sys._MEIPASS)  # type: ignore
    dotenv_path = bundle_dir / '.env'
    load_dotenv(dotenv_path=dotenv_path, override=True)
else:
    # Normal execution – look for .env in working directory or parents
    load_dotenv()

# Always attempt to load centralized per-user .env as a fallback (won't override already-set vars)
central_env = os.path.join(os.path.expanduser("~"), ".s3sync_Purvaj", ".env")
load_dotenv(dotenv_path=central_env, override=False)

AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
S3_ENDPOINT_URL = os.getenv("S3_ENDPOINT_URL")
AWS_REGION = os.getenv("AWS_REGION")
S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME")

missing = [
    var
    for var, val in [
        ("AWS_ACCESS_KEY_ID", AWS_ACCESS_KEY_ID),
        ("AWS_SECRET_ACCESS_KEY", AWS_SECRET_ACCESS_KEY),
        ("S3_ENDPOINT_URL", S3_ENDPOINT_URL),
        ("AWS_REGION", AWS_REGION),
        ("S3_BUCKET_NAME", S3_BUCKET_NAME),
    ]
    if not val
]
if missing:
    raise EnvironmentError(
        f"Missing required environment variables: {', '.join(missing)}"
    )

# Initialize the boto3 S3 client
s3 = boto3.client(
    "s3",
    aws_access_key_id=AWS_ACCESS_KEY_ID,
    aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
    endpoint_url=S3_ENDPOINT_URL,
    region_name=AWS_REGION,
)


# Transfer tuning (safe defaults; overridable via .env)
def _int_from_env(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except Exception:
        return default

MAX_UPLOAD_THREADS = _int_from_env("MAX_UPLOAD_THREADS", 4)
MULTIPART_CHUNK_MB = _int_from_env("MULTIPART_CHUNK_MB", 8)
MULTIPART_THRESHOLD_MB = _int_from_env("MULTIPART_THRESHOLD_MB", 8)

transfer_config = TransferConfig(
    multipart_threshold=max(5 * 1024 * 1024, MULTIPART_THRESHOLD_MB * 1024 * 1024),
    multipart_chunksize=max(5 * 1024 * 1024, MULTIPART_CHUNK_MB * 1024 * 1024),
    max_concurrency=max(1, MAX_UPLOAD_THREADS),
    use_threads=True,
)


from .s3_upload_log_helper import log_s3_upload

def upload_file(local_file_path, s3_path, upload_type="fresh"):
    try:
        s3.upload_file(local_file_path, S3_BUCKET_NAME, s3_path, Config=transfer_config)
        print(f"✅ Uploaded: {local_file_path} -> s3://{S3_BUCKET_NAME}/{s3_path}")
        try:
            log_s3_upload(s3_path, upload_type=upload_type)
        except Exception as log_exc:
            print(f"[WARN] Could not log upload to s3sync_table: {log_exc}")
    except Exception as e:
        print(f"❌ Failed to upload {local_file_path} to {s3_path}: {e}")
        raise


def upload_directory(local_dir, s3_prefix):
 
    if not os.path.isdir(local_dir):
        print(
            f"❌ Error: Provided path '{local_dir}' is not a directory or does not exist."
        )
        return

    for root, _, files in os.walk(local_dir):
        for file in files:
            local_path = os.path.join(root, file)
            relative_path = os.path.relpath(local_path, local_dir)
            s3_key = os.path.join(s3_prefix, relative_path).replace("\\", "/")
            try:
                upload_file(local_path, s3_key)
            except Exception as e:
                print(f"❌ Skipped: {local_path}")


def get_s3_folders():

    folders = []
    paginator = s3.get_paginator("list_objects_v2")
    try:
        for page in paginator.paginate(Bucket=S3_BUCKET_NAME, Delimiter="/"):
            if "CommonPrefixes" in page:
                for prefix in page["CommonPrefixes"]:
                    folder_name = prefix["Prefix"].rstrip("/")
                    folders.append(folder_name)
    except Exception as e:
        print(f"❌ Failed to list folders in S3 bucket: {e}")
    return folders


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Upload file or directory to S3/DigitalOcean Space, or list top-level folders."
    )
    parser.add_argument("--file", help="Local file path to upload")
    parser.add_argument("--s3-path", help="S3 object key for file upload")
    parser.add_argument("--dir", help="Local directory to upload")
    parser.add_argument("--s3-prefix", help="S3 prefix for directory upload")
    parser.add_argument(
        "--list-folders",
        action="store_true",
        help="List top-level folders in the S3 bucket",
    )
    args = parser.parse_args()

    if args.file and args.s3_path:
        upload_file(args.file, args.s3_path)
    elif args.dir and args.s3_prefix:
        upload_directory(args.dir, args.s3_prefix)
    elif args.list_folders:
        folders = get_s3_folders()
        print("Top-level folders in S3 bucket:")
        for folder in folders:
            print(f"- {folder}")
    else:
        print("Usage examples:")
        print(
            "  python cloud/s3_handler.py --file C:/foo/bar.jpg --s3-path Location/Pandit/Bahi/bar.jpg"
        )
        print(
            "  python cloud/s3_handler.py --dir C:/foo/records --s3-prefix Location/Pandit/Bahi/records"
        )
        print("  python cloud/s3_handler.py --list-folders")
