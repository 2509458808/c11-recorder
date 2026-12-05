# C11 Recorder

面向C11车机的Android记录仪与可独立部署的多车辆远程看车服务。当前版本0.1.9，采用车辆账户密码，同一个服务器地址和端口管理多台车。

## 功能

- 四路预览、分段H.264/MP4录像、照片、锁定片段和回放。
- 录像与照片直接写入授权的可移除U盘；无可写U盘时暂停保存，预览与远程看车仍可工作。
- 本地哨兵检测与车辆转向信号补盲，依赖兼容车机接口和权限。
- 远程看车按账户隔离四路画面、观看租约、通道与帧率；无人观看时不上传图片。
- 车机生成只包含服务器地址和账户的二维码，手机扫码后仍需输入密码。
- 服务器car数字菜单：新增账户、账户名列表、改密、删除、状态和重启。

## 开始使用

服务器只用Python标准库，可以独立部署，无需Android原生组件、Docker或数据库：

- [Ubuntu24.04 + systemd，从零部署到8888端口](docs/DEPLOYMENT.md)
- [Android源码构建](docs/BUILD.md)
- [外部原生组件与许可范围](docs/NATIVE_DEPENDENCIES.md)
- [上传GitHub与发布说明](docs/RELEASING.md)
- [服务API与限制](server/README.md)

源码目录：

```text
app/src/         Android Java源码与通用QR编码器
app/native-assets.json  本地外部组件兼容性清单
server/          Python HTTP服务、网页、systemd、car安装脚本
remote-test/     明确标记的合成图片发布器
tests/          账户、多车隔离、流协议、网页及菜单测试
tools/          构建、原生依赖检查与测试工具
docs/           部署、构建、外部依赖和发布说明
```

公开包不包含参考应用APK、其原生库/模型/测试照片、签名、真实账户、服务器环境配置、SDK或构建产物。Android源码可阅读和编译验证，但要构建具备采集/推理能力的APK，须自行合法准备匹配接口的外部原生组件。服务器与网页没有这些依赖。

## 测试

在仓库根目录执行：

```bash
python -m unittest discover -s tests -p 'test_*.py'
node tests/test_viewer.cjs
```

本地合成发布器可以验证无人观看、开始观看、停止观看的实际上传流程，见remote-test/README.md。GitHub Actions运行基础服务器、网页和Java协议测试，不使用真实车辆或账户。

## 兼容性与边界

Android包名cn.personal.c11recorder，arm64-v8a，minSdk/targetSdk 28。面向特定车机的接口不保证兼容其他车型或系统版本。通道映射、权限、方向、U盘拔插和长时间运行必须在目标车辆验证。模拟器测试不等于实车验收。

远程服务只保留最新JPEG，不提供历史录像回放或归档。观看流是MJPEG，目标FPS可选1/3/5/10/15/20，实际速度受采集、CPU和网络限制。账户变更通过重启服务生效；重启会清空缓存与会话。

HTTP部署不加密账户密码与画面，需要加密时使用HTTPS并保留车端证书验证。--trust-proxy只用于受信代理后端，不能直接对公网启用。

## 许可证

原创源码与文档按 [MIT](LICENSE) 整理。第三方QR源码保留Project Nayuki的MIT版权和许可；设备原生组件与模型不在本仓库许可范围内，见 [第三方声明](THIRD_PARTY_NOTICES.md)。

贡献请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)；安全问题反馈见 [SECURITY.md](SECURITY.md)。
