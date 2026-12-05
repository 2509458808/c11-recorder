# 外部原生依赖与许可边界

本仓库公开Android Java源码、Python服务和网页源码。当前采集/JNI/推理实现依赖外部预编译组件；仓库不包含这些组件的原生源码，也不宣称它们使用本仓库的开源许可证。

开发版本中的下列文件来自参考应用或其随附组件，当前没有足以确认对外再分发许可的完整材料，因此公开包排除这些二进制、模型及参考APK：

| 本地预期位置 | 用途 |
| --- | --- |
| app/lib/arm64-v8a/libkakanative.so | JNI、零拷贝与本地推理接口 |
| app/assets/bin/xp_capture | 车机摄像头采集程序 |
| app/assets/bin/cam_probe | 摄像头枚举 |
| app/assets/bin/libais_client.so | 采集依赖 |
| app/assets/bin/libmmosal_proprietary.so | 设备厂商运行库 |
| app/assets/bin/libuhab.so | 设备厂商运行库 |
| app/assets/models/yolox_s.ncnn.bin | 检测模型权重 |
| app/assets/models/yolox_s.ncnn.param | 检测模型参数 |

使用者需要自行取得合法可用、与目标车机和本仓库接口兼容的这些组件，再按表格放入本地目录。分发使用这些组件构建的APK前，应另外确认其许可。参考应用的存在、文件名或校验值不代表授予再分发许可。

`app/native-assets.json` 仅记录开发版兼容性校验值。预检：

```bash
python tools/check_native_assets.py
```

使用不同版本组件需要重新验证接口/ABI兼容性，再有依据地调整校验清单；不要直接跳过校验。服务器和网页的运行、测试不依赖以上任何原生文件。

Android SelfTest 还使用 `app/assets/models/test/bus.jpg` 和 `zidane.jpg`；公开包不分发参考应用随附的测试图片。若执行相关自检，须自行准备合法测试资产并核对测试预期。`remote-test/frames` 是项目生成的明确标记合成测试画面，与这些图片不同。

独立QR编码器 `io.nayuki.qrcodegen` 采用Project Nayuki的MIT许可证，原始版权声明与许可文本保留在各Java源文件头部。该通用源码可随公开包分发，见根目录THIRD_PARTY_NOTICES.md。
