"""End-to-end & Negative Safety Gate Test Suite for Handheld Theme Studio."""
from __future__ import annotations

import os
import shutil
import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path

from studio.builder_3ds import build_3ds_theme
from studio.builder_psv import build_psv_theme
from studio.config import DEFAULT_SCRATCH_DIR
from studio.deployer import register_psv_appdb_local
from studio.importer import import_existing_library
from studio.media import download_media_url, generate_filmstrip_and_autopick, normalize_media_url, probe_video
from studio.models import load_project, new_project_dict, project_dir, save_project
from studio.validator import validate_3ds_bcstm, validate_3ds_zip, validate_psv_theme


class SafetyGateTests(unittest.TestCase):
    def test_mono_bcstm_is_strictly_blocked(self) -> None:
        """CRITICAL REGRESSION TEST: Mono (ch=1) BCSTM MUST be blocked before reaching any 3DS."""
        # Craft a minimal valid-looking CSTM header with channels=1, INFO=0xc0
        buf = bytearray(0x200)
        buf[0:4] = b"CSTM"
        struct.pack_into("<H", buf, 4, 0xFEFF)
        struct.pack_into("<HIIH", buf, 6, 0x40, 0x02000000, len(buf), 1)
        struct.pack_into("<HHII", buf, 0x14, 0x4000, 0, 0x40, 0xC0)  # INFO block at 0x40, size 0xC0
        buf[0x40:0x44] = b"INFO"
        s_off = 0x40 + 0x20
        buf[s_off] = 2      # DSP-ADPCM
        buf[s_off + 1] = 1  # loop
        buf[s_off + 2] = 1  # MONO! (causes 2s 3DS freeze!)
        struct.pack_into("<I", buf, s_off + 4, 16000)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "evil_mono.bcstm"
            p.write_bytes(buf)
            res = validate_3ds_bcstm(p, run_decode_test=False)
            self.assertFalse(res["passed"], "Mono BCSTM must NEVER pass safety gate!")
            joined = " ".join(res["errors"])
            self.assertIn("channels=1", joined)
            self.assertIn("0xc0", joined)

    def test_psv_musicui_and_corrupt_vtv_are_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td) / "bad_vta"
            tdir.mkdir()
            (tdir / "bg_loop.vtv").write_bytes(b"VTV1" + b"\x00" * 60)
            (tdir / "theme.xml").write_text(
                """<?xml version="1.0"?>
                <theme><HomeProperty><m_vtaExtensions><m_effects>
                <Effect id="1" image="bg_loop.vtv"><Track/></Effect>
                </m_effects></m_vtaExtensions><MusicUI/></HomeProperty></theme>""",
                encoding="utf-8",
            )
            res = validate_psv_theme(tdir)
            self.assertFalse(res["passed"])
            joined = " ".join(res["errors"])
            self.assertIn("MusicUI", joined)
            self.assertIn("afterFade", joined)

    def test_psv_appdb_utf16le_registration_and_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "app.db"
            conn = sqlite3.connect(str(db))
            conn.execute(
                """CREATE TABLE tbl_theme (
                    id TEXT PRIMARY KEY,
                    packageImageFilePath TEXT,
                    homePreviewFilePath TEXT,
                    startPreviewFilePath TEXT,
                    contentVer INTEGER,
                    size INTEGER,
                    type INTEGER,
                    titleDefault BLOB,
                    providerDefault BLOB
                )"""
            )
            conn.commit()
            conn.close()

            res = register_psv_appdb_local(db, "demo_theme_vta", "Demo 3DS+PSV 主题", "Studio")
            self.assertEqual(res["action"], "inserted")
            self.assertEqual(res["full_id"], "ux0:customtheme/demo_theme_vta")

            conn = sqlite3.connect(str(db))
            row = conn.execute("SELECT titleDefault, providerDefault, type FROM tbl_theme WHERE id=?", (res["full_id"],)).fetchone()
            conn.close()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], "Demo 3DS+PSV 主题".encode("utf-16-le"))
            self.assertEqual(row[1], "Studio".encode("utf-16-le"))
            self.assertEqual(row[2], 100)

    def test_bilibili_and_youtube_url_normalization(self) -> None:
        u1, p1 = normalize_media_url("BV1CF4m1j7t1")
        self.assertEqual((u1, p1), ("https://www.bilibili.com/video/BV1CF4m1j7t1", "bilibili"))

        u2, p2 = normalize_media_url("【ずっと真夜中でいいのに】 https://www.bilibili.com/video/BV1CF4m1j7t1/?p=2&spm_id_from=333.337")
        self.assertEqual((u2, p2), ("https://www.bilibili.com/video/BV1CF4m1j7t1?p=2", "bilibili"))

        u3, p3 = normalize_media_url("【分享】超好听 https://b23.tv/AbCdEf1 快来听")
        self.assertEqual((u3, p3), ("https://b23.tv/AbCdEf1", "bilibili"))

        u4, p4 = normalize_media_url("https://youtu.be/kbNdx0yqbZE?si=abc")
        self.assertEqual((u4, p4), ("https://youtu.be/kbNdx0yqbZE?si=abc", "youtube"))

    def test_windows_ffmpeg_backend_and_path_safety(self) -> None:
        """Verifies Windows FFmpeg probe/rotation logic and cross-platform path containment."""
        from unittest import mock
        import json
        from studio import media as m
        from studio.server import _is_safe_media_path
        from studio.config import PROJECTS_DIR

        # Path containment must allow workspace files and reject parent traversal
        self.assertTrue(_is_safe_media_path(PROJECTS_DIR / "demo" / "preview.png"))
        self.assertFalse(_is_safe_media_path(Path("/etc/passwd")))

        # Verify ffprobe rotation handling (portrait video stored 1280x720 with -90 deg rotation)
        fake_stdout = json.dumps({
            "streams": [{
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "30000/1001",
                "side_data_list": [{"rotation": -90}],
            }],
            "format": {"duration": "123.45"},
        })
        fake_res = mock.Mock(returncode=0, stdout=fake_stdout, stderr="")
        with mock.patch.object(m, "_require_ffmpeg", return_value=("ffmpeg.exe", "ffprobe.exe")):
            with mock.patch.object(m.subprocess, "run", return_value=fake_res) as mocked_run:
                meta = m._probe_video_ffmpeg("C:\\Videos\\vertical.mp4")
                self.assertTrue(meta["is_portrait"])
                self.assertEqual((meta["width"], meta["height"]), (720, 1280))
                self.assertAlmostEqual(meta["duration"], 123.45, places=2)
                self.assertEqual(mocked_run.call_args[0][0][0], "ffprobe.exe")


class RealMediaAndBuildTests(unittest.TestCase):
    def test_real_end_to_end_3ds_and_psv_build_and_safety_gate(self) -> None:
        """Builds BOTH a real 3DS ZIP and a real 3-page PS Vita VTA theme from a real local MP4/M4A."""
        vid_env = os.environ.get("HTS_TEST_VIDEO", "").strip()
        aud_env = os.environ.get("HTS_TEST_AUDIO", "").strip()
        vid = Path(vid_env) if vid_env else (DEFAULT_SCRATCH_DIR / "batch5_work" / "15_video.mp4" if DEFAULT_SCRATCH_DIR else Path(""))
        aud = Path(aud_env) if aud_env else (DEFAULT_SCRATCH_DIR / "batch5_work" / "15_audio.m4a" if DEFAULT_SCRATCH_DIR else Path(""))
        if not (vid.is_file() and aud.is_file()):
            self.skipTest("Set HTS_TEST_VIDEO and HTS_TEST_AUDIO to run full real-media build test")

        pid = "selftest_e2e_lain"
        pdir = project_dir(pid)
        if pdir.exists():
            shutil.rmtree(pdir)
        try:
            proj = new_project_dict(
                project_id=pid,
                title="SelfTest Lain Duvet",
                short_title="SelfTest Lain",
                video_path=str(vid),
                audio_path=str(aud),
            )
            pid = proj["id"]
            pdir = project_dir(pid)
            meta = probe_video(vid)
            self.assertGreater(meta["duration"], 30.0)
            proj["source"].update(meta)

            strip = generate_filmstrip_and_autopick(vid, pdir / "filmstrip", count=8, num_psv_pages=3)
            self.assertEqual(len(strip["filmstrip"]), 8)
            proj["source"]["filmstrip"] = strip["filmstrip"]
            proj["theme_3ds"]["top_time_sec"] = strip["recommended_3ds"]["top_time_sec"]
            proj["theme_3ds"]["bottom_time_sec"] = strip["recommended_3ds"]["bottom_time_sec"]
            proj["theme_3ds"]["bgm_max_sec"] = 45.0  # fast test build
            proj["theme_psv"]["pages"] = strip["recommended_psv_pages"][:3]
            proj["theme_psv"]["clip_frames"] = 12    # fast 2s @ 6fps
            proj["theme_psv"]["bgm_max_sec"] = 20.0  # fast real AT9 encode for test
            save_project(proj)

            # 1. Real 3DS build + kame-tools + stereo BCSTM decode verification
            r3 = build_3ds_theme(proj)
            self.assertTrue(r3["validation"]["passed"], f"3DS validation failed: {r3['validation']['errors']}")
            self.assertTrue(Path(r3["zip_path"]).is_file())
            self.assertEqual(r3["validation"]["meta"]["bgm"]["channels"], 2)
            self.assertEqual(r3["validation"]["meta"]["bgm"]["info_size"], 0x100)

            # 2. Real PSV build + VTV1 zlib + 8-bit indexed PNG + AT9 + XML verification
            proj = load_project(pid)
            rp = build_psv_theme(proj)
            self.assertTrue(rp["validation"]["passed"], f"PSV validation failed: {rp['validation']['errors']}")
            self.assertEqual(len(rp["validation"]["meta"]["vtvs"]), 3)
            self.assertTrue((Path(rp["theme_dir"]) / "bgm.at9").is_file())
        finally:
            if pdir.exists():
                shutil.rmtree(pdir)


if __name__ == "__main__":
    unittest.main(verbosity=2)
