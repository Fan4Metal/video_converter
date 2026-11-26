"""Цепочки обработки видео и порядок отката при ошибке аппаратных фильтров."""
from dataclasses import dataclass

from vc.media_probe import display_dimensions
from vc.settings import RESOLUTION_LIMITS, resolution_filter, target_resolution


HW_DECODE_ARGS = ("-hwaccel", "cuda")
VULKAN_DEVICE_ARGS = (
    "-init_hw_device", "cuda=vc_cuda:0",
    "-init_hw_device", "vulkan=vc_vk@vc_cuda",
    "-filter_hw_device", "vc_vk",
)
LIBPLACEBO_FILTER = (
    "libplacebo=inherit_device=1:format=yuv420p"
    ":colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"
    ":tonemapping=bt.2390:peak_detect=1:gamut_mode=perceptual"
    ":downscaler=lanczos:dithering=blue"
)
# Метаданные исходного HDR не должны попадать ни в SEI, ни в боксы MP4 SDR.
STRIP_HDR_FILTER = ",".join(
    f"sidedata=mode=delete:type={kind}"
    for kind in (
        "MASTERING_DISPLAY_METADATA", "CONTENT_LIGHT_LEVEL", "DYNAMIC_HDR_PLUS",
        "DOVI_RPU_BUFFER", "DOVI_METADATA", "DYNAMIC_HDR_VIVID",
    )
)


@dataclass(frozen=True)
class VideoProcessing:
    backend: str = "cpu"
    input_args: tuple[str, ...] = ()
    label: str = "Обработка и декодирование: CPU"

    @property
    def pixel_format(self) -> str:
        return "cuda" if self.backend in ("cuda", "vulkan") else "yuv420p"


def needs_tonemap(info: dict, mode: int) -> bool:
    return mode == 1 or (mode != 2 and bool(info.get("requires_tonemap")))


def needs_resize(info: dict, max_res: int) -> bool:
    if max_res not in RESOLUTION_LIMITS:
        return False
    w, h = display_dimensions(info)
    return not (w and h) or target_resolution(w, h, max_res) != (w, h)


def processing_attempts(
    info: dict, skip_video: bool, tonemap_mode: int, max_res: int,
    nvenc: bool, gpu_tonemap: bool,
) -> list[VideoProcessing]:
    if skip_video:
        return [VideoProcessing()]
    attempts = []
    tonemap = needs_tonemap(info, tonemap_mode)
    if nvenc and tonemap and gpu_tonemap:
        # Авторотация CUDA-кадров зависит от формата и фильтров сборки FFmpeg.
        # Поворот в RAM перед загрузкой сохраняет прежнюю геометрию и метки.
        if not info.get("rotation"):
            attempts.append(VideoProcessing(
                "vulkan",
                (*VULKAN_DEVICE_ARGS, "-hwaccel", "cuda", "-hwaccel_device", "vc_cuda",
                 "-hwaccel_output_format", "cuda"),
                "HDR→SDR: NVDEC → Vulkan/libplacebo → NVENC (без RAM)",
            ))
        attempts.append(VideoProcessing(
            "vulkan", VULKAN_DEVICE_ARGS,
            "HDR→SDR: декодирование CPU → Vulkan/libplacebo → NVENC",
        ))
    elif (
        nvenc and not tonemap and not needs_resize(info, max_res)
        and not info.get("rotation") and info.get("pix_fmt") in ("yuv420p", "nv12")
        and info.get("color_range") != "pc"
    ):
        # Без пересчёта пикселей: те же 8-битные 4:2:0 кадры прямо в NVENC.
        # Масштабирование остаётся на CPU: CUDA Lanczos не дал устойчивого
        # выигрыша в замерах и меняет результат интерполяции.
        attempts.append(VideoProcessing(
            "cuda", (*HW_DECODE_ARGS, "-hwaccel_output_format", "cuda"),
            "SDR: NVDEC → NVENC (без RAM, без изменения пикселей)",
        ))
    # Profile 5 не имеет HDR10-совместимого базового слоя. Обычный zscale
    # даёт неверные цвета; при отказе libplacebo следует сообщить об ошибке.
    if tonemap and str(info.get("dolby_profile")) == "5":
        return attempts
    if nvenc:
        attempts.append(VideoProcessing("cpu", HW_DECODE_ARGS, "Декодирование NVDEC, фильтры CPU"))
    attempts.append(VideoProcessing())
    return attempts


def video_filter(info: dict, max_res: int, tonemap: bool, processing: VideoProcessing) -> str:
    resize = needs_resize(info, max_res)
    if processing.backend == "cuda":
        return "null"
    if processing.backend == "vulkan":
        pl = LIBPLACEBO_FILTER
        if resize:
            long_side, short_side = RESOLUTION_LIMITS[max_res]
            pl += (
                f":w='if(gte(iw,ih),min(iw,{long_side}),min(iw,{short_side}))'"
                f":h='if(gte(iw,ih),min(ih,{short_side}),min(ih,{long_side}))'"
                ":force_original_aspect_ratio=decrease:force_divisible_by=2"
            )
        # hwupload, в отличие от hwmap, поддерживает обе стороны CUDA/Vulkan
        # на Windows. Копирование выполняется внутри GPU.
        return f"hwupload,{pl},{STRIP_HDR_FILTER},hwupload=derive_device=cuda,format=cuda"
    if tonemap:
        # Один проход zscale вместо двух, без изменения кривой/яркости Hable.
        vf = (
            "zscale=t=linear:npl=30:p=bt709,format=gbrpf32le,"
            "tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=pc,format=yuv420p"
        )
        if resize:
            vf += f",{resolution_filter(max_res)}"
        return f"{vf},{STRIP_HDR_FILTER}"
    vf = "format=yuv420p"
    return f"{vf},{resolution_filter(max_res)}" if resize else vf
