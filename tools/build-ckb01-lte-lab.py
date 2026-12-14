#!/usr/bin/env python3
"""Build the explicit bench lab against the existing bench ABI-link directory."""
import argparse,pathlib,subprocess,shlex
p=argparse.ArgumentParser();p.add_argument('--toolchain',required=True,type=pathlib.Path);p.add_argument('--build-dir',required=True,type=pathlib.Path);a=p.parse_args()
root=pathlib.Path(__file__).resolve().parents[1];b=a.build_dir.resolve();cc=a.toolchain/'bin/aarch64-openwrt-linux-musl-gcc'
flags=shlex.split(subprocess.check_output(['pkg-config','--cflags','qmi-glib','qrtr-glib','json-c'],text=True))
subprocess.run([str(cc),'-std=c11','-D_GNU_SOURCE','-Os','-Wall','-Wextra','-Werror','-I'+str(root/'packages/ckb01-modem/src'),*flags,str(root/'tools/ckb01-lte-lab.c'),*[str(b/('cli-'+x+'.o')) for x in ('codec','discovery','transport')],'-L'+str(b),'-Wl,--no-as-needed',*['-l:'+x for x in ('libqmi-glib.so.5','libqrtr-glib.so.0','libgio-2.0.so.0','libjson-c.so.5')],'-o',str(b/'ckb01-lte-lab')],check=True)
print(b/'ckb01-lte-lab')
