# Android 源码构建

## 环境

- Windows + PowerShell，JDK 17（javac、jar、keytool可用）。
- Python 3.11或更新，安装 `requirements-dev.txt` 中的开发依赖。
- Android SDK：API 35平台、build-tools 35.0.1、可选platform-tools用于ADB。
- arm64-v8a车机原生组件，见 [NATIVE_DEPENDENCIES.md](NATIVE_DEPENDENCIES.md)。公开源码包不包含这些原应用二进制、模型及原生实现源码。

项目使用原生Java/View/Canvas与PowerShell构建脚本，不是Gradle工程。包名 `cn.personal.c11recorder`，minSdk/targetSdk 28；提升targetSdk需重新验证私有目录采集程序与车机兼容性。

## 构建

在项目根目录运行：

```powershell
python -m pip install -r requirements-dev.txt
python tools/check_native_assets.py
./build.ps1 -BuildToolsPath 'D:/Android/Sdk/build-tools/35.0.1' -AndroidJar 'D:/Android/Sdk/platforms/android-35/android.jar'
```

把示例路径换成自己的SDK目录。也可设置ANDROID_HOME或ANDROID_SDK_ROOT后直接运行 `./build.ps1`。`tools/bootstrap.ps1` 提供API35平台下载，build-tools需使用官方SDK Manager安装。

原生依赖缺失或SHA256不匹配时预检会列出文件并停止，避免产出缺依赖的APK。通过编译、DEX、打包、对齐、签名和内容验证后，输出 `dist/c11-personal-0.1.9.apk`。

首次构建会在private目录生成新的签名与签名密码。自行备份这两项；后续升级使用相同签名。不要上传private目录到GitHub。公开源码包不包含现有APK或签名。

## 本地测试

服务器测试不需要Android原生资产：

```powershell
python -m unittest discover -s tests -p "test_*.py"
node tests/test_viewer.cjs
```

协议Java测试：

```powershell
New-Item -ItemType Directory -Force build/tests | Out-Null
javac -encoding UTF-8 -d build/tests app/src/cn/personal/c11recorder/MacfProtocol.java tests/MacfProtocolTest.java
java -cp build/tests MacfProtocolTest
```

实际合成画面发布器测试：`python tools/test_demand_integration.py`。它只访问本地隔离服务；不会使用真实车机凭据。QR测试、实际Caddy测试、帧率测试需要各自的Java/OpenCV/Caddy或相应工具，见对应脚本参数。

Android原生自检另需 [NATIVE_DEPENDENCIES.md](NATIVE_DEPENDENCIES.md) 中的可选测试图片和已授权原生组件。模拟器验证不能替代实车的摄像头枚举、方向映射、车辆信号权限、U盘拔插和稳定性测试。
