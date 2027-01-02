from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Job:
    id: str
    name: str
    type: str  # adbsync | mtp | ios_backup | rclone | ffs | script
    group: str = "device"  # device | sync
    source: str = ""
    destination: str = ""
    exclude: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    # MTP-specific
    device_name: str = ""
    recursive: bool = False
    # ios_backup-specific: "iPhone" or "iPad". Only consulted the first time the job runs,
    # to stop it binding itself to the wrong kind of device; after that the UDID decides.
    device_class: str = ""
    # mtp-specific: id of the ios_backup job for the same physical device. Windows names
    # every iPhone "Apple iPhone", so before copying photos the executor checks the device
    # on the cable against the UDID that job is bound to.
    same_device_as: str = ""
    # FFS-specific
    ffs_batch: str = ""
    # Pre-run check: path that must exist before running (e.g. drive letter for camera)
    test_path: str = ""
    # Post-step: PowerShell script to run after the job succeeds (e.g. immich upload after camera sync)
    post_script: str = ""
    # adbsync-specific: encoding for adb shell output. Use "latin-1" for devices with
    # non-UTF-8 filenames (e.g. game handhelds) so directory listings don't crash.
    adb_encoding: str = ""
    # Rclone-specific
    rclone_command: str = "copy"
    rclone_config_create: str = ""
    flags: dict[str, Any] = field(default_factory=dict)
    # rclone: several folders in one job. Each part is {source, destination, exclude?}; the
    # job runs one rclone command per part with the job's command and flags, carries on
    # past a failed part, and fails at the end if any part failed. Used instead of
    # source/destination, e.g. nas_data (George 2026-11-12: one job, not one per folder).
    parts: list[dict[str, Any]] = field(default_factory=list)
    # Script-specific
    script_path: str = ""
    # Extra arguments appended to the script command line (e.g. "-Bucket backup-2026-07-12")
    script_args: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a dict suitable for YAML output."""
        d: dict[str, Any] = {"name": self.name, "type": self.type, "group": self.group}
        if self.source:
            d["source"] = self.source
        if self.destination:
            d["destination"] = self.destination
        if self.exclude:
            d["exclude"] = self.exclude
        if self.depends_on:
            d["depends_on"] = self.depends_on
        if self.device_name:
            d["device_name"] = self.device_name
        if self.recursive:
            d["recursive"] = True
        if self.device_class:
            d["device_class"] = self.device_class
        if self.same_device_as:
            d["same_device_as"] = self.same_device_as
        if self.ffs_batch:
            d["ffs_batch"] = self.ffs_batch
        if self.test_path:
            d["test_path"] = self.test_path
        if self.post_script:
            d["post_script"] = self.post_script
        if self.adb_encoding:
            d["adb_encoding"] = self.adb_encoding
        if self.type == "rclone":
            d["rclone_command"] = self.rclone_command
            if self.rclone_config_create:
                d["rclone_config_create"] = self.rclone_config_create
            if self.flags:
                d["flags"] = self.flags
            if self.parts:
                d["parts"] = self.parts
        if self.script_path:
            d["script_path"] = self.script_path
        if self.script_args:
            d["script_args"] = self.script_args
        return d


@dataclass
class ToolPaths:
    adb: str = "platform-tools/adb.exe"
    adbsync: str = "adbsync.exe"
    rclone: str = "rclone/rclone.exe"
    media_device_copier: str = "MediaDeviceCopier.exe"
    freefile_sync: str = "FreeFileSync.exe"


class _Loader(yaml.SafeLoader):
    """SafeLoader that notes repeated keys. YAML keeps the last one without a word, so a second
    job given an id already in use makes the first disappear from the list."""

    def __init__(self, stream: Any):
        super().__init__(stream)
        self.repeated: list[str] = []

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode):
                continue
            if key.value in seen:
                self.repeated.append(f"'{key.value}' is there twice (the second time on line "
                                     f"{key.start_mark.line + 1}); only the last one is used")
            seen.add(key.value)
        return super().construct_mapping(node, deep)


class ConfigChanged(OSError):
    """The config file is not the one this window loaded, so saving would undo someone's edit."""


class ConfigManager:
    def __init__(self, config_path: Path):
        self.config_path = config_path
        self.base_dir = config_path.parent
        self.tools = ToolPaths()
        self.jobs: dict[str, Job] = {}
        # What load() found that would leave something out without an error; the window shows it.
        self.problems: list[str] = []
        self._raw: dict[str, Any] = {}
        # The file as last read or written here; False until then.
        self._on_disk: bytes | None | bool = False

    def load(self) -> None:
        self.problems = []
        self._on_disk = self._read_disk()
        if self._on_disk is None:
            self._raw = {"tools": {}, "jobs": {}}
            return
        loader = _Loader(self._on_disk.decode("utf-8"))
        try:
            self._raw = loader.get_single_data() or {"tools": {}, "jobs": {}}
        finally:
            loader.dispose()
        self.problems += loader.repeated
        tools_data = self._raw.get("tools", {})
        if tools_data:
            self.tools = ToolPaths(
                adb=tools_data.get("adb", self.tools.adb),
                adbsync=tools_data.get("adbsync", self.tools.adbsync),
                rclone=tools_data.get("rclone", self.tools.rclone),
                media_device_copier=tools_data.get("media_device_copier", self.tools.media_device_copier),
                freefile_sync=tools_data.get("freefile_sync", self.tools.freefile_sync),
            )
        self.jobs = {}
        for job_id, job_data in self._raw.get("jobs", {}).items():
            self.jobs[job_id] = self._parse_job(job_id, job_data)
        known = {f.name for f in fields(Job)} - {"id"}
        for key in tools_data or {}:
            if key not in {f.name for f in fields(ToolPaths)}:
                self.problems.append(f"tools: '{key}' is not a setting and is ignored")
        for job_id, job in self.jobs.items():
            for key in self._raw["jobs"][job_id]:
                if key not in known:
                    self.problems.append(f"job {job_id}: '{key}' is not a setting and is ignored")
            for part in job.parts:
                for key in set(part) - {"source", "destination", "exclude"}:
                    self.problems.append(f"job {job_id}, a part: '{key}' is not a setting and is ignored")
            for dep in job.depends_on or []:
                if dep not in self.jobs:
                    self.problems.append(f"job {job_id} depends on '{dep}', which is not a job")
            if job.parts and (job.source or job.destination or job.exclude):
                self.problems.append(f"job {job_id} has parts, so its own source, destination and "
                                     "exclude are not used")

    def _read_disk(self) -> bytes | None:
        try:
            return self.config_path.read_bytes()
        except FileNotFoundError:
            return None

    def _parse_job(self, job_id: str, data: dict[str, Any]) -> Job:
        return Job(
            id=job_id,
            name=data.get("name", job_id),
            type=data.get("type", "script"),
            group=data.get("group", "device"),
            source=data.get("source", ""),
            destination=data.get("destination", ""),
            exclude=data.get("exclude", []),
            depends_on=data.get("depends_on", []),
            device_name=data.get("device_name", ""),
            recursive=data.get("recursive", False),
            device_class=data.get("device_class", ""),
            same_device_as=data.get("same_device_as", ""),
            ffs_batch=data.get("ffs_batch", ""),
            test_path=data.get("test_path", ""),
            post_script=data.get("post_script", ""),
            adb_encoding=data.get("adb_encoding", ""),
            rclone_command=data.get("rclone_command", "copy"),
            rclone_config_create=data.get("rclone_config_create", ""),
            flags=data.get("flags", {}),
            parts=data.get("parts") or [],
            script_path=data.get("script_path", ""),
            script_args=data.get("script_args", ""),
        )

    def save(self) -> None:
        # The app reads the config once, at start, and can stay open for days. Writing its copy
        # over a file edited meanwhile silently took those edits out again.
        disk = self._read_disk()
        if self._on_disk is not False and disk is not None and disk != self._on_disk:
            raise ConfigChanged(f"{self.config_path.name} was changed outside this window since it "
                                "was loaded. Restart savesheet to load the new version, then make "
                                "this edit again.")
        tools_dict = {
            "adb": self.tools.adb,
            "adbsync": self.tools.adbsync,
            "rclone": self.tools.rclone,
            "media_device_copier": self.tools.media_device_copier,
            "freefile_sync": self.tools.freefile_sync,
        }
        jobs_dict = {}
        for job_id, job in self.jobs.items():
            jobs_dict[job_id] = job.to_dict()
        output = {"tools": tools_dict, "jobs": jobs_dict}
        # Written beside it and swapped in: the config sits on a network share, and a save
        # cut off part-way in place could leave a file that still loads but has lost jobs.
        tmp = self.config_path.with_name(self.config_path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.dump(output, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
        written = tmp.read_bytes()
        os.replace(tmp, self.config_path)
        self._on_disk = written

    def _save_jobs(self, jobs: dict[str, Job]) -> None:
        """Save with these jobs, or keep the ones there were: a change reported as not saved
        must not run from memory, or be written by the next save."""
        before, self.jobs = self.jobs, jobs
        try:
            self.save()
        except BaseException:
            self.jobs = before
            raise

    def add_job(self, job: Job) -> None:
        self._save_jobs({**self.jobs, job.id: job})

    def update_job(self, job: Job) -> None:
        self._save_jobs({**self.jobs, job.id: job})

    def delete_job(self, job_id: str) -> None:
        self._save_jobs({k: v for k, v in self.jobs.items() if k != job_id})

    def get_jobs_by_group(self) -> dict[str, list[Job]]:
        groups: dict[str, list[Job]] = {}
        for job in self.jobs.values():
            groups.setdefault(job.group, []).append(job)
        return groups
