# 第三方组件声明

本项目原创源码与文档采用根目录MIT许可证；第三方源码保留各自的许可与版权。

## QR Code generator library

- 作者：Project Nayuki。
- 来源：https://github.com/nayuki/QR-Code-generator
- 路径：app/src/io/nayuki/qrcodegen。
- 许可：MIT，各Java源文件头部保留完整原始许可文本与版权声明。
- 文件：QrCode.java、QrSegment.java、BitBuffer.java、DataTooLongException.java。
- 用途：车机本地生成远程看车二维码，无在线二维码服务依赖。

## 外部原生资产

当前车机适配需要设备厂商运行库、采集程序、JNI库与检测模型。公开包没有分发这些原应用二进制或模型，也没有其原生源码。本项目MIT许可不适用于它们。所需文件与校验方式见 [docs/NATIVE_DEPENDENCIES.md](docs/NATIVE_DEPENDENCIES.md)。

## 开发工具

Android SDK、JDK、Python、Node.js、androguard、loguru、可选Caddy及OpenCV由使用者自行安装，遵循各自许可。公开包不包含这些工具的安装包、SDK或可执行程序。

remote-test/frames中的图片为本项目生成、明确标记为测试画面的合成图，不是实车拍摄或参考应用随附测试照片。
