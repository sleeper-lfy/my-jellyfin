# 构建 LibVLC Android 播放时钟补丁

Lumen 使用 LibVLC Android 3.7.7 的 Java 接口。修补版替换同一版本的原生库，普通文件沿用 VLC 原生解复用和预缓冲。Gradle 为手机构建读取仓库内的 `android/libvlc/libvlc-all-3.7.7-lumen.aar` 读取修补版，也可以传入 `-PlumenLibVlcAar=/绝对路径/libvlc.aar`。手机构建缺少补丁库时会停止。仅模拟器构建在缺少本地替代库时使用 Maven Central 版本。

1. 检出 [LibVLC JNI](https://code.videolan.org/videolan/libvlcjni) 的 `0b8dc65efb203c86a0476bc337ddd99ecf1c0ef6`。从该目录运行上游的 `buildsystem/get-vlc.sh`，取得 VLC `84177b2273abc5c4300234e6e18b55a4d2dd5a03` 并应用 JNI 项目的 Android 补丁。再对其 `vlc` 子目录应用 [Lumen 补丁](seamless-rate.patch)。
2. 按上游说明配置 Android SDK、JDK 和主机构建工具。使用 NDK r27 分别运行 `buildsystem/compile-libvlc.sh -a arm64 --release` 和 `-a x86_64 --release`，使用 NDK r21e 运行 `-a arm --release`。手机 APK 使用 ARM64 和 ARMv7。x86_64 用于模拟器测试。构建使用上游默认的 contrib 模块及其许可组合。
3. 获取 [VideoLAN 原始 AAR](https://repo.maven.apache.org/maven2/org/videolan/android/libvlc-all/3.7.7/libvlc-all-3.7.7.aar)，运行以下命令。脚本核对原始 AAR、原生库架构和补丁标记，并随制品保存补丁和摘要。

```sh
python scripts/stage-android-libvlc.py --upstream-aar /path/to/libvlc-all-3.7.7.aar \
  --native-dir /path/to/libvlcjni/libvlc/jni/libs --output android/libvlc/libvlc-all-3.7.7-lumen.aar
python scripts/build-android-cloud.py :app:testDebugUnitTest :app:lintDebug :app:assembleDebug
```

模拟器构建可在第一条命令追加 `--abi x86_64 --output /path/to/libvlc-emulator.aar`，Gradle 则传入 `-PlumenEmulatorAbi -PlumenLibVlcAar=/path/to/libvlc-emulator.aar`。

受限网络构建用 [contrib-sources.json](contrib-sources.json) 校验本地源码缓存。该文件保存原始归档的 SHA-512，及重新归档的固定 Git 提交和实际 SHA-512。替代归档必须先匹配记录的摘要，再用对应摘要替换 VLC contrib 校验表中的这一项。与上游一致的归档可直接用于 VLC 的 `contrib/tarballs`。

如果使用替代的 Fontconfig 源码归档，或工作路径含有 ld（例如 build），请在 VLC 源码根目录额外应用 [构建兼容补丁](build-host.patch)。它用 Automake 生成缺失的构建文件，并修正 x264 的交叉编译器路径。
