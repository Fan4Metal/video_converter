"""Регрессии выбора GPU/CPU, HDR-метаданных и повторов конвертации."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from vc.conversion import ConversionMixin
from vc.media_probe import parse_hdr_info, parse_video_info
from vc.settings import RowSettings, resolution_filter
from vc.video_processing import VideoProcessing, needs_tonemap, processing_attempts, video_filter


SDR = {
    "codec": "h264", "width": 1920, "height": 1080, "rotation": 0,
    "pix_fmt": "yuv420p", "color_range": "tv", "requires_tonemap": False, "hdr_type": "SDR",
}
HDR = {**SDR, "codec": "hevc", "width": 3840, "height": 2160,
       "pix_fmt": "yuv420p10le", "requires_tonemap": True, "hdr_type": "HDR10 / PQ"}


class ProcessingTests(unittest.TestCase):
    def attempts(self, info=SDR, **kwargs):
        options = dict(skip_video=False, tonemap_mode=0, max_res=0, nvenc=True, gpu_tonemap=True)
        return processing_attempts(info, **(options | kwargs))

    def test_native_sdr_keeps_pixels_on_gpu_and_has_cpu_fallbacks(self):
        attempts = self.attempts()
        self.assertEqual([a.backend for a in attempts], ["cuda", "cpu", "cpu"])
        self.assertIn("-hwaccel_output_format", attempts[0].input_args)
        self.assertEqual(video_filter(SDR, 0, False, attempts[0]), "null")
        self.assertEqual(attempts[0].pixel_format, "cuda")
        self.assertEqual(attempts[-1].input_args, ())

    def test_sdr_resize_keeps_existing_lanczos_chain(self):
        attempts = self.attempts(max_res=720)
        self.assertTrue(all(a.backend == "cpu" for a in attempts))
        self.assertEqual(video_filter(SDR, 720, False, attempts[0]),
                         "format=yuv420p," + resolution_filter(720))

    def test_resolution_limit_that_does_not_resize_can_use_cuda(self):
        self.assertEqual(self.attempts(max_res=1080)[0].backend, "cuda")

    def test_rotation_full_range_and_high_bit_depth_keep_sdr_cpu_processing(self):
        for changes in ({"rotation": 90}, {"color_range": "pc"}, {"pix_fmt": "yuv420p10le"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.attempts(SDR | changes)[0].backend, "cpu")

    def test_hdr_uses_gpu_and_can_retry_with_software_decode(self):
        attempts = self.attempts(HDR)
        self.assertEqual([a.backend for a in attempts], ["vulkan", "vulkan", "cpu", "cpu"])
        self.assertIn("-hwaccel_output_format", attempts[0].input_args)
        self.assertNotIn("-hwaccel", attempts[1].input_args)
        vf = video_filter(HDR, 1080, True, attempts[0])
        self.assertIn("tonemapping=bt.2390", vf)
        self.assertIn("peak_detect=1", vf)
        self.assertIn("dithering=blue", vf)
        self.assertIn("force_original_aspect_ratio=decrease:force_divisible_by=2", vf)
        self.assertNotIn("hwdownload", vf)
        self.assertIn("DOVI_METADATA", vf)

    def test_rotated_hdr_keeps_nvdec_and_rotates_in_vulkan(self):
        for rotation, rotate in ((90, "transpose_vulkan=dir=cclock"), (-90, "transpose_vulkan=dir=clock"),
                                 (-180, "flip_vulkan")):
            with self.subTest(rotation=rotation):
                info = HDR | {"rotation": rotation}
                attempts = self.attempts(info)
                gpu = attempts[0]
                self.assertIn("-hwaccel_output_format", gpu.input_args)
                self.assertIn("-noautorotate", gpu.input_args)
                self.assertEqual(gpu.input_args[gpu.input_args.index("-display_rotation") + 1], "0")
                self.assertTrue(video_filter(info, 0, True, gpu).startswith(f"hwupload,{rotate},libplacebo="))
                # Повтор с программным декодированием поворачивает авторотацией на CPU.
                self.assertNotIn("-noautorotate", attempts[1].input_args)
                self.assertTrue(video_filter(info, 0, True, attempts[1]).startswith("hwupload,libplacebo="))

    def test_unusual_rotation_uses_software_autorotation_before_gpu(self):
        attempt = self.attempts(HDR | {"rotation": 45})[0]
        self.assertEqual(attempt.backend, "vulkan")
        self.assertNotIn("-hwaccel", attempt.input_args)

    def test_hdr_can_use_cpu_without_full_ffmpeg_or_nvenc(self):
        self.assertEqual(self.attempts(HDR, gpu_tonemap=False)[0].backend, "cpu")
        attempts = self.attempts(HDR, nvenc=False)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0].input_args, ())
        vf = video_filter(HDR, 0, True, attempts[0])
        self.assertIn("zscale=t=linear:npl=30:p=bt709", vf)
        self.assertIn("MASTERING_DISPLAY_METADATA", vf)
        self.assertNotIn("MASTERING_DISPLAY_METADATA", video_filter(SDR, 0, False, attempts[0]))

    def test_profile_five_never_falls_back_to_incorrect_hdr10_colors(self):
        info = HDR | {"dolby_profile": 5}
        self.assertEqual([a.backend for a in self.attempts(info)], ["vulkan", "vulkan"])
        self.assertEqual(self.attempts(info, gpu_tonemap=False), [])

    def test_modes_and_stream_copy(self):
        self.assertTrue(needs_tonemap(SDR, 1))
        self.assertFalse(needs_tonemap(HDR, 2))
        self.assertEqual(self.attempts(HDR, skip_video=True), [VideoProcessing()])
        self.assertTrue(all(a.backend == "cpu" for a in self.attempts(HDR, tonemap_mode=2)))


class MetadataTests(unittest.TestCase):
    def test_hlg_is_tonemapped_in_auto(self):
        hdr = parse_hdr_info({"streams": [{"codec_type": "video", "color_transfer": "arib-std-b67"}]})
        self.assertTrue(hdr["requires_tonemap"])

    def test_dolby_profile_is_read_from_side_data_and_retained_for_processing(self):
        info = parse_video_info({"streams": [{
            "codec_type": "video", "pix_fmt": "yuv420p10le", "color_range": "tv",
            "side_data_list": [{"side_data_type": "DOVI configuration record", "dv_profile": 8}],
        }]})
        self.assertEqual(info["dolby_profile"], 8)
        self.assertEqual(info["pix_fmt"], "yuv420p10le")
        self.assertTrue(info["requires_tonemap"])

    def test_bt2020_sdr_is_not_tonemapped(self):
        hdr = parse_hdr_info({"streams": [{"codec_type": "video", "color_primaries": "bt2020"}]})
        self.assertFalse(hdr["requires_tonemap"])


class ConversionRetryTests(unittest.TestCase):
    def converter(self):
        converter = ConversionMixin()
        converter.nvenc_available = True
        converter.log = SimpleNamespace(AppendText=Mock())
        return converter

    def run_conversion(self, converter, info=HDR):
        return converter.run_ffmpeg_with_progress(
            "input.mkv", "output.mp4", [], [], 10.0, None,
            RowSettings(is_global=False), video_info=info,
        )

    @patch("vc.conversion.wx.CallAfter", side_effect=lambda fn, *args: fn(*args))
    @patch("vc.conversion.check_gpu_tonemap_available", return_value=True)
    def test_retry_rebuilds_both_input_and_output_arguments(self, *_):
        converter = self.converter()
        converter._run_ffmpeg_process = Mock(side_effect=[False, False, True])
        self.assertTrue(self.run_conversion(converter))
        commands = [call.args[0] for call in converter._run_ffmpeg_process.call_args_list]
        self.assertIn("-hwaccel_output_format", commands[0])
        self.assertIn("libplacebo", commands[0][commands[0].index("-vf") + 1])
        self.assertNotIn("-hwaccel", commands[1])
        self.assertIn("libplacebo", commands[1][commands[1].index("-vf") + 1])
        self.assertEqual(commands[2][commands[2].index("-pix_fmt") + 1], "yuv420p")
        self.assertIn("tonemap=hable", commands[2][commands[2].index("-vf") + 1])
        self.assertTrue(all(cmd[-1] == "output.mp4" for cmd in commands))

    @patch("vc.conversion.wx.CallAfter", side_effect=lambda fn, *args: fn(*args))
    @patch("vc.conversion.check_gpu_tonemap_available", return_value=True)
    def test_cancellation_does_not_retry(self, *_):
        converter = self.converter()
        converter._run_ffmpeg_process = Mock(return_value=None)
        self.assertFalse(self.run_conversion(converter))
        self.assertEqual(converter._run_ffmpeg_process.call_count, 1)


if __name__ == "__main__":
    unittest.main()
