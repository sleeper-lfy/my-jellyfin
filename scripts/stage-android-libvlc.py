"""Replace the native libraries in the verified LibVLC Android AAR for local builds."""

import argparse
import hashlib
import pathlib
import tempfile
import zipfile


REPO = pathlib.Path(__file__).resolve().parents[1]
UPSTREAM_SHA256 = 'b48dab96e0e90e34cce3861963500c144a5aadb1b249d501d6a4b104d849e61b'
VLC_REVISION = '84177b2273abc5c4300234e6e18b55a4d2dd5a03'
JNI_REVISION = '0b8dc65efb203c86a0476bc337ddd99ecf1c0ef6'
LIBRARIES = ('libvlc.so', 'libvlcjni.so', 'libc++_shared.so')
ELF = {'arm64-v8a': (2, 183), 'armeabi-v7a': (1, 40), 'x86_64': (2, 62)}


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def verify_library(path, abi):
    with path.open('rb') as source:
        header = source.read(20)
    elf_class, machine = ELF[abi]
    if (header[:6] != b'\x7fELF' + bytes((elf_class, 1))
            or header[16:20] != b'\x03\x00' + machine.to_bytes(2, 'little')):
        raise ValueError(f'{path} is not a {abi} shared library')
    if path.name == 'libvlc.so' and b'lumen-seamless-rate\x00' not in path.read_bytes():
        raise ValueError(f'{path} lacks the playback clock patch')


def stage(args):
    if digest(args.upstream_aar) != UPSTREAM_SHA256:
        raise ValueError('Expected the unmodified VideoLAN LibVLC Android 3.7.7 AAR')
    patch = args.patch.read_bytes()
    if b'lumen-seamless-rate' not in patch:
        raise ValueError('Expected the corresponding Lumen playback clock source patch')

    binaries = {}
    metadata = {
        'clockPatch': '1',
        'vlcRevision': VLC_REVISION,
        'jniRevision': JNI_REVISION,
        'upstreamAarSha256': UPSTREAM_SHA256,
        'sourcePatchSha256': hashlib.sha256(patch).hexdigest(),
    }
    for abi in dict.fromkeys(args.abi):
        for library in LIBRARIES:
            path = args.native_dir / abi / library
            verify_library(path, abi)
            binaries[f'jni/{abi}/{library}'] = path
            metadata[f'{abi}.{library}.sha256'] = digest(path)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temporary:
        staged = pathlib.Path(temporary) / args.output.name
        with zipfile.ZipFile(args.upstream_aar) as original, \
                zipfile.ZipFile(staged, 'w', compression=zipfile.ZIP_DEFLATED) as package:
            for entry in original.infolist():
                if not entry.filename.startswith('jni/'):
                    package.writestr(entry, original.read(entry))
            for name, path in binaries.items():
                package.write(path, name)
            package.writestr('assets/licenses/LumenLibVLC.properties',
                             ''.join(f'{key}={value}\n' for key, value in metadata.items()))
            package.writestr('assets/licenses/LumenLibVLC.patch', patch)
        staged.replace(args.output)
    print(f'{digest(args.output)}  {args.output}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream-aar', required=True, type=pathlib.Path)
    parser.add_argument('--native-dir', required=True, type=pathlib.Path,
                        help='NDK output containing an ABI directory for each selected architecture')
    parser.add_argument('--patch', type=pathlib.Path,
                        default=REPO / 'android/libvlc/seamless-rate.patch')
    parser.add_argument('--abi', action='append', choices=ELF,
                        help='ABI to include, defaults to the two phone ABIs')
    parser.add_argument('--output', type=pathlib.Path,
                        default=REPO / '.local/libvlc/libvlc-all-3.7.7-lumen.aar')
    args = parser.parse_args()
    if args.abi is None:
        args.abi = ['arm64-v8a', 'armeabi-v7a']
    try:
        stage(args)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
