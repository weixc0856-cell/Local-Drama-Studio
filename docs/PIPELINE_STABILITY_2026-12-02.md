# 生产管线稳定性变更与验收 · 2026-12-02

## 变更日志

| 范围 | 行为 |
| --- | --- |
| 图片生产 | ComfyUI 离线直接失败。写出的交付图片需大于 10 KiB，并通过 Pillow 校验，之后才原子发布并记录为 COMPLETED。失败时保留已有交付。显式 dry-run 记录为 VALIDATED。 |
| Wan 视频 | 每次调用分配唯一 job_id。ComfyUI 首尾帧、输出帧、FFmpeg 中间文件和交付视频使用任务级目录。新成片位于 deliver/<project>/<job_id>/，CLI 日志记录实际交付文件。 |
| 影视批处理 | 使用规范 JSON 与 SHA-256 为参数、模型、工作流版本与内容、参考图生成输入指纹，命中后仍校验现有产物的哈希。旧记录缺少输入指纹时，重新执行一次以建立缓存。 |
| 工作台调度 | 原子竞争同类任务锁。并发冲突的任务进入 BLOCKED。异常或子进程达到 24 小时总运行上限时停止进程并结束任务，服务重启清理遗留的 PENDING 和 RUNNING。 |
| CLI 取消 | 提交前写入 ComfyUI prompt ID。取消只对该 ID 请求 /queue 删除与 /interrupt。远端请求失败时保留 CANCELLING 供重试。历史记录若缺少 prompt ID，只能取消本地进程。 |
| Windows 进程检查 | GPU 锁复用项目现有的 PID 状态查询。Windows 使用 OpenProcess / GetExitCodeProcess。 |

## 测试报告

- 故障复现阶段有 12 项定向测试因旧行为失败。修复后定向套件 41 项通过，随后扩展的稳定性测试文件 18 项通过。
- 最终工作树一次收集并执行 600 项，含原来的 582 项和新增 18 项。600 项通过，0 项失败，0 项跳过，耗时 128.29 秒。仅有 Starlette TestClient 的依赖弃用警告。
- 此次完整运行没有 KeyboardInterrupt。旧 GPU 锁在 Windows 使用 os.kill(pid, 0)，本机 0 对应 CTRL_C_EVENT。已去掉该控制台信号路径，历史中断的具体来源仍未确认。参见 [Python 的 Windows 信号行为](https://docs.python.org/3.12/library/os.html#os.kill)。
- 开启 Python UTF-8 模式以匹配测试中 Atlas 子进程的 UTF-8 解码。没有排除用例。

复验命令

    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    .venv\Scripts\python.exe -m pytest -o addopts='' -o faulthandler_timeout=60 -q --tb=short

完整输出写入 output_root/reviews/pipeline-stability-pytest.log。

## 本机生产 ComfyUI

重启前通过 /queue 确认在跑和待跑任务均为 0。重启后 /system_stats 恢复，ComfyUI 0.43.0 的 /object_info 分别返回 DWPreprocessor 和 DepthAnythingV2Preprocessor，均来自 comfyui_controlnet_aux。启动日志确认 ControlNet Aux c2655d2 使用 CPUExecutionProvider 和共享权重缓存。本轮验收服务和节点注册，未发起生成或人物镜头对照。

安装与既有节点推理记录见 [ComfyUI 管线](COMFYUI_PIPELINE_UPGRADE.md)。
