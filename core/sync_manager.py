# core/sync_manager.py

import os
import traceback

from core.sync_db import (
    connect_db,
    init_db,
    get_file_hash,
    is_file_synced,
    mark_file_synced,
    log_failed_upload,
    add_to_retry_queue,
)
from cloud.s3_handler import upload_file
from utils.mysql_db import (
    get_vendor_id_by_user_id,
    is_rejected_in_qc,
    get_qc_status_for_image,
    get_qc_counts_flexible_with_bahi,
)
from core.settings_manager import SettingsManager

settings = SettingsManager()


class SyncManager:
    def __init__(self):
        self.sync_paused = False

    def pause_sync(self):
        self.sync_paused = True

    def resume_sync(self):
        self.sync_paused = False

    def sync_bahi_folder(self, bahi_path, s3_base_path, root_folder, db_conn):
        subfolders = ["RECORD", "COVER", "SUCHI"]

        s3_subfolder = settings.get_s3_subfolder()

        import concurrent.futures
        upload_tasks = []
        results = []
        for sub in subfolders:
            if self.sync_paused:
                print("⏸️ Sync paused due to network or user request.")
                return

            local_dir = os.path.join(bahi_path, sub)
            if not os.path.exists(local_dir):
                continue

            # Derive batch identifiers once per subfolder
            rel_bahi = os.path.relpath(bahi_path, root_folder).replace("\\", "/")
            parts_bahi = rel_bahi.split('/')
            location_b = parts_bahi[0] if len(parts_bahi) > 0 else ""
            pandit_b = parts_bahi[1] if len(parts_bahi) > 1 else ""
            bahi_b = parts_bahi[2] if len(parts_bahi) > 2 else ""
            record_type_b = sub

            # Resolve user/vendor part for QC prefix once
            uid_for_prefix_global = ""
            try:
                subfolder_cfg = settings.get_s3_subfolder()
                user_id_global = subfolder_cfg.split('/')[0] if subfolder_cfg else ""
                vendor_id_global = get_vendor_id_by_user_id(user_id_global) or ""
                uid_for_prefix_global = (
                    vendor_id_global
                    or (user_id_global.split('_')[0] if '_' in user_id_global else user_id_global)
                )
            except Exception:
                uid_for_prefix_global = ""

            # Auto-detect reupload-only mode per bahi/subfolder: if QC has any entries
            auto_only_rej = False
            try:
                acc_cnt, rej_cnt = get_qc_counts_flexible_with_bahi(
                    uid_for_prefix_global,
                    location_b,
                    pandit_b,
                    bahi_b,
                    record_type_b,
                )
                auto_only_rej = (acc_cnt or 0) + (rej_cnt or 0) > 0
            except Exception:
                auto_only_rej = False

            for entry in os.scandir(local_dir):
                if not entry.is_file():
                    continue
                file_name = entry.name
                file_path = entry.path

                rel_key = os.path.relpath(file_path, root_folder).replace("\\", "/")
                final_key = f"{s3_subfolder}/{rel_key}"
                mtime = os.path.getmtime(file_path)
                file_hash = get_file_hash(file_path)

                if is_file_synced(db_conn, rel_key, mtime, file_hash):
                    print(f"✔ Skipped '{rel_key}' (already synced, unchanged)")
                    continue

                def upload_and_log(file_path=file_path, final_key=final_key, rel_key=rel_key, mtime=mtime, file_hash=file_hash, uid_for_prefix=uid_for_prefix_global, location=location_b, pandit=pandit_b, bahi=bahi_b, record_type=record_type_b, auto_only_rej_flag=auto_only_rej):
                    from core.sync_db import connect_db
                    thread_db_conn = connect_db(root_folder)
                    try:
                        # Determine upload type: fresh or reupload (based on QC rejected status)
                        # Extract per-file name
                        parts = rel_key.split('/')
                        file_name_only = parts[4] if len(parts) > 4 else os.path.basename(file_path)

                        # Determine QC status for the file: None / Accepted / Rejected
                        qc_status = None
                        try:
                            qc_status = get_qc_status_for_image(uid_for_prefix, location, pandit, bahi, record_type, file_name_only)
                        except Exception:
                            qc_status = None

                        # Decide upload_type
                        if (qc_status or "").strip().lower() == "rejected":
                            upload_type = "reupload"
                        else:
                            upload_type = "fresh"  # includes first-time (no QC record) and accepted if mode is off

                        # If ONLY_REJECTED_REUPLOAD is enabled OR auto-detected mode for this bahi/subfolder, allow only QC-rejected
                        try:
                            only_rej_mode = settings.only_rejected_reupload_mode() or bool(auto_only_rej_flag)
                        except Exception:
                            only_rej_mode = bool(auto_only_rej_flag)
                        if only_rej_mode:
                            status_l = (qc_status or "").strip().lower()
                            if status_l != "rejected":
                                reason = "QC Accepted" if status_l == "accepted" else "No QC record"
                                print(f"⏭️  Skipping '{rel_key}' ({reason}); ONLY_REJECTED_REUPLOAD is ON")
                                return

                        print(f"⬆️  Uploading '{file_path}' to S3: '{final_key}' as {upload_type} ...")
                        upload_file(file_path, final_key, upload_type=upload_type)
                        mark_file_synced(thread_db_conn, rel_key, mtime, file_hash)
                        print(f"✅ Uploaded and logged '{rel_key}'")
                    except Exception as e:
                        print(f"❌ Upload failed for {rel_key}: {e}")
                        log_failed_upload(thread_db_conn, rel_key, str(e))
                        add_to_retry_queue(thread_db_conn, rel_key, "upload_failed")
                        traceback.print_exc()
                    finally:
                        thread_db_conn.close()

                upload_tasks.append(upload_and_log)

        if upload_tasks:
            # Thread pool size from env (defaults to 4)
            try:
                max_workers = int(os.getenv("MAX_UPLOAD_THREADS", "4"))
            except Exception:
                max_workers = 4
            max_workers = max(1, max_workers)
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [executor.submit(task) for task in upload_tasks]
                for future in concurrent.futures.as_completed(futures):
                    try:
                        future.result()
                    except Exception as exc:
                        print(f"[ThreadPool] Upload task generated an exception: {exc}")

    def _has_pending_in_dir(self, dir_path, root_folder, db_conn):
        """Return True if *dir_path* has any eligible file not yet marked synced.

        Eligibility mirrors sync rules:
        - If reupload-only (manual toggle ON or auto-detected via QC counts) → only QC-Rejected count as pending.
        - Otherwise → any unsynced file counts as pending.
        """
        if not os.path.exists(dir_path):
            return False

        # Derive identifiers: location/pandit/bahi/subfolder
        try:
            subfolder = os.path.basename(dir_path)
            bahi_path = os.path.dirname(dir_path)
            pandit_path = os.path.dirname(bahi_path)
            location_path = os.path.dirname(pandit_path)
            bahi = os.path.basename(bahi_path)
            pandit = os.path.basename(pandit_path)
            location = os.path.basename(location_path)
        except Exception:
            subfolder = os.path.basename(dir_path)
            bahi = pandit = location = ""

        # Resolve uid/vendor prefix
        uid_for_prefix_global = ""
        try:
            subfolder_cfg = settings.get_s3_subfolder()
            user_id_global = subfolder_cfg.split('/')[0] if subfolder_cfg else ""
            vendor_id_global = get_vendor_id_by_user_id(user_id_global) or ""
            uid_for_prefix_global = (
                vendor_id_global
                or (user_id_global.split('_')[0] if '_' in user_id_global else user_id_global)
            )
        except Exception:
            uid_for_prefix_global = ""

        # Auto-detect reupload-only for this subfolder
        auto_only_rej = False
        try:
            acc_cnt, rej_cnt = get_qc_counts_flexible_with_bahi(
                uid_for_prefix_global, location, pandit, bahi, subfolder
            )
            auto_only_rej = (acc_cnt or 0) + (rej_cnt or 0) > 0
        except Exception:
            auto_only_rej = False

        try:
            only_rej_mode = settings.only_rejected_reupload_mode() or bool(auto_only_rej)
        except Exception:
            only_rej_mode = bool(auto_only_rej)

        for entry in os.scandir(dir_path):
            if not entry.is_file():
                continue
            file_name = entry.name
            file_path = entry.path
            rel_key = os.path.relpath(file_path, root_folder).replace("\\", "/")
            mtime = os.path.getmtime(file_path)
            file_hash = get_file_hash(file_path)
            if is_file_synced(db_conn, rel_key, mtime, file_hash):
                continue

            if only_rej_mode:
                # Consider pending only if QC says Rejected
                try:
                    qc_status = get_qc_status_for_image(
                        uid_for_prefix_global, location, pandit, bahi, subfolder, os.path.basename(file_path)
                    )
                except Exception:
                    qc_status = None
                if (qc_status or "").strip().lower() != "rejected":
                    continue
                return True
            else:
                return True

        return False

    def has_pending_files(self, bahi_path, root_folder, db_conn):
        subfolders = ["RECORD", "COVER", "SUCHI"]
        for sub in subfolders:
            local_dir = os.path.join(bahi_path, sub)
            if not os.path.exists(local_dir):
                continue
            if self._has_pending_in_dir(local_dir, root_folder, db_conn):
                return True
        return False

    def get_sync_status(self, root_folder):
        """
        Returns a dict mapping each bahi path to its sync status ("Synced" or "Not Synced").
        """
        db_conn = connect_db(root_folder)
        init_db(db_conn)
        status = {}
        for location in os.listdir(root_folder):
            loc_path = os.path.join(root_folder, location)
            if not os.path.isdir(loc_path):
                continue
            for pandit in os.listdir(loc_path):
                pandit_path = os.path.join(loc_path, pandit)
                if not os.path.isdir(pandit_path):
                    continue
                for bahi in os.listdir(pandit_path):
                    bahi_path = os.path.join(pandit_path, bahi)
                    if not os.path.isdir(bahi_path):
                        continue
                    pending_bahi = self.has_pending_files(bahi_path, root_folder, db_conn)
                    status[bahi_path] = "Not Synced" if pending_bahi else "Synced"

                    # evaluate each subfolder individually
                    for sub in ["COVER", "SUCHI", "RECORD"]:
                        sub_path = os.path.join(bahi_path, sub)
                        if not os.path.isdir(sub_path):
                            continue
                        pending_sub = self._has_pending_in_dir(sub_path, root_folder, db_conn)
                        status[sub_path] = "Not Synced" if pending_sub else "Synced"
        db_conn.close()
        return status

    def count_total_bahis(self, root_folder):
        if (
            not root_folder
            or not os.path.exists(root_folder)
            or not os.path.isdir(root_folder)
        ):
            print("❌ Error: Cannot count Bahis, invalid root folder.")
            return 0
        count = 0
        for location in os.listdir(root_folder):
            loc_path = os.path.join(root_folder, location)
            if os.path.isdir(loc_path):
                for pandit in os.listdir(loc_path):
                    pandit_path = os.path.join(loc_path, pandit)
                    if os.path.isdir(pandit_path):
                        for bahi in os.listdir(pandit_path):
                            bahi_path = os.path.join(pandit_path, bahi)
                            if os.path.isdir(bahi_path):
                                count += 1
        return count

    def count_pending_files(self, root_folder):
        db_conn = connect_db(root_folder)
        init_db(db_conn)
        count = 0
        for location in os.listdir(root_folder):
            loc_path = os.path.join(root_folder, location)
            if not os.path.isdir(loc_path):
                continue
            for pandit in os.listdir(loc_path):
                pandit_path = os.path.join(loc_path, pandit)
                if not os.path.isdir(pandit_path):
                    continue
                for bahi in os.listdir(pandit_path):
                    bahi_path = os.path.join(pandit_path, bahi)
                    if not os.path.isdir(bahi_path):
                        continue
                    subfolders = ["RECORD", "COVER", "SUCHI"]

                    # Precompute identifiers per bahi/subfolder like in sync_bahi_folder
                    rel_bahi = os.path.relpath(bahi_path, root_folder).replace("\\", "/")
                    parts_bahi = rel_bahi.split('/')
                    location_b = parts_bahi[0] if len(parts_bahi) > 0 else ""
                    pandit_b = parts_bahi[1] if len(parts_bahi) > 1 else ""
                    bahi_b = parts_bahi[2] if len(parts_bahi) > 2 else ""

                    # Resolve user/vendor id once
                    uid_for_prefix_global = ""
                    try:
                        subfolder_cfg = settings.get_s3_subfolder()
                        user_id_global = subfolder_cfg.split('/')[0] if subfolder_cfg else ""
                        vendor_id_global = get_vendor_id_by_user_id(user_id_global) or ""
                        uid_for_prefix_global = (
                            vendor_id_global
                            or (user_id_global.split('_')[0] if '_' in user_id_global else user_id_global)
                        )
                    except Exception:
                        uid_for_prefix_global = ""

                    for sub in subfolders:
                        folder = os.path.join(bahi_path, sub)
                        if not os.path.exists(folder):
                            continue

                        # Auto-detect per-subfolder reupload-only mode
                        record_type_b = sub
                        auto_only_rej = False
                        try:
                            acc_cnt, rej_cnt = get_qc_counts_flexible_with_bahi(
                                uid_for_prefix_global,
                                location_b,
                                pandit_b,
                                bahi_b,
                                record_type_b,
                            )
                            auto_only_rej = (acc_cnt or 0) + (rej_cnt or 0) > 0
                        except Exception:
                            auto_only_rej = False

                        # Manual override via settings
                        try:
                            only_rej_mode = settings.only_rejected_reupload_mode() or bool(auto_only_rej)
                        except Exception:
                            only_rej_mode = bool(auto_only_rej)

                        for file_name in os.listdir(folder):
                            file_path = os.path.join(folder, file_name)
                            if not os.path.isfile(file_path):
                                continue
                            rel_key = os.path.relpath(file_path, root_folder).replace("\\", "/")
                            mtime = os.path.getmtime(file_path)
                            file_hash = get_file_hash(file_path)
                            if is_file_synced(db_conn, rel_key, mtime, file_hash):
                                continue

                            if only_rej_mode:
                                # Only count if QC says Rejected
                                file_name_only = os.path.basename(file_path)
                                try:
                                    qc_status = get_qc_status_for_image(
                                        uid_for_prefix_global,
                                        location_b,
                                        pandit_b,
                                        bahi_b,
                                        record_type_b,
                                        file_name_only,
                                    )
                                except Exception:
                                    qc_status = None
                                if (qc_status or "").strip().lower() != "rejected":
                                    continue
                                count += 1
                            else:
                                # Count all unsynced files
                                count += 1
        db_conn.close()
        return count

    def sync_root_folder(
        self, root_folder, progress_callback=None, bahi_status_callback=None
    ):
        db_conn = connect_db(root_folder)
        init_db(db_conn)
        total_bahis = self.count_total_bahis(root_folder)
        synced = 0

        for location in os.listdir(root_folder):
            location_path = os.path.join(root_folder, location)
            if not os.path.isdir(location_path):
                continue
            for pandit in os.listdir(location_path):
                pandit_path = os.path.join(location_path, pandit)
                if not os.path.isdir(pandit_path):
                    continue
                for bahi in os.listdir(pandit_path):
                    bahi_path = os.path.join(pandit_path, bahi)
                    if not os.path.isdir(bahi_path):
                        continue
                    s3_base = f"{location}/{pandit}/{bahi}"

                    if self.sync_paused:
                        print("⏸️ Sync paused due to network or user request.")
                        db_conn.close()
                        return

                    try:
                        if self.has_pending_files(bahi_path, root_folder, db_conn):
                            self.sync_bahi_folder(
                                bahi_path, s3_base, root_folder, db_conn
                            )
                            if bahi_status_callback:
                                bahi_status_callback(bahi_path, "✅ Synced")
                        else:
                            if bahi_status_callback:
                                bahi_status_callback(bahi_path, "✔ Skipped")
                    except Exception as e:
                        if bahi_status_callback:
                            bahi_status_callback(bahi_path, "❌ Failed")
                        print(f"❌ Error syncing Bahi: {bahi_path}: {e}")
                        traceback.print_exc()

                    synced += 1
                    if progress_callback:
                        progress_callback(synced, total_bahis, bahi)

        db_conn.close()
        print("🚩 Sync completed for all available folders.")


# Jotting down random pieces for info
sync_manager_instance = SyncManager()
sync_bahi_folder = sync_manager_instance.sync_bahi_folder
sync_root_folder = sync_manager_instance.sync_root_folder
has_pending_files = sync_manager_instance.has_pending_files
count_total_bahis = sync_manager_instance.count_total_bahis
count_pending_files = sync_manager_instance.count_pending_files

__all__ = [
    "sync_bahi_folder",
    "sync_root_folder",
    "has_pending_files",
    "count_total_bahis",
    "count_pending_files",
    "SyncManager",
]
