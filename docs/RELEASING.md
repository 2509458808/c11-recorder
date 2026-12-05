# 上传 GitHub 与发布

## 导入源码

解压 c11-recorder-github-source.zip，将其中c11-recorder目录的内容作为仓库根目录。README.md、server/、app/和docs/应位于根目录；不要上传整个压缩包代替源码目录。

GitHub创建空仓库后，可以在解压目录执行下列命令。替换示例仓库地址，核对git status只包含公开源码与文档：

```bash
git init
git add .
git status --short
git commit -m "Initial open source release"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPOSITORY.git
git push -u origin main
```

仓库名与用户名由你自行选择，源码包没有硬编码真实GitHub地址。本次只准备文件，未替你创建仓库或推送。

## 公开范围

源码包包含原创Android Java代码、Python服务、网页、本地合成测试发布器、测试、构建脚本、第三方QR源码及文档。以MIT许可整理原创代码，QR保持上游MIT声明。原应用APK、提取的原生库和模型、参考测试照片、签名、实际账户、内部分析记录和构建工具不进入公开包。

服务器可独立运行。Android构建需要自行合法准备外部原生组件，见NATIVE_DEPENDENCIES.md。不要在未确认组件再分发许可时把含这些组件的现有APK上传GitHub Releases。

## 发布检查

- 根目录LICENSE、THIRD_PARTY_NOTICES.md与README许可范围一致。
- 没有真实server/.env、accounts.json、private或TLS私钥。
- 没有个人服务器IP、硬编码本机SDK路径、实车照片或参考应用二进制。
- 部署说明与代码版本一致，尤其是8888端口、账户权限和图片长度协议。
- 基础测试通过。签名APK发布前另完成原生资产许可、构建、签名及目标车机兼容性验证。

服务器更新包可以由仓库server目录打包，明确排除实际.env、账户目录和缓存。部署时保留既有账户、环境配置及运行中的service端口配置。
