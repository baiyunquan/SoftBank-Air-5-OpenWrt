#!/usr/bin/env python3
"""Bench-only cross build; ABI link stubs NEVER get deployed.

Firmware packages use real OpenWrt staging libraries. This local build embeds
SQLite to avoid installing/upgrading libraries on a live router. All other
runtime libraries already exist on the measured 6.18.64 image.
"""
import argparse
import pathlib
import shlex
import subprocess

p=argparse.ArgumentParser()
p.add_argument('--toolchain',required=True,type=pathlib.Path)
p.add_argument('--native-prefix',required=True,type=pathlib.Path)
p.add_argument('--sqlite',required=True,type=pathlib.Path)
p.add_argument('--output',required=True,type=pathlib.Path)
p.add_argument('--with-cli',action='store_true')
a=p.parse_args()
root=pathlib.Path(__file__).resolve().parents[1]
src=root/'packages/ckb01-modem'
a.output.mkdir(parents=True,exist_ok=True)
cc=a.toolchain/'bin/aarch64-openwrt-linux-musl-gcc'
nm=cc.with_name('aarch64-openwrt-linux-musl-nm')
flags=shlex.split(subprocess.check_output(['pkg-config','--cflags','qmi-glib','qrtr-glib','gio-unix-2.0','json-c'],text=True))
objects=[]
sources=[src/'console'/x for x in ['daemon.c','qmi.c','sms.c','store.c','metrics.c','wire.c','vendor/pdu.c','vendor/ucs2_to_utf8.c']]
sources += [src/'src'/x for x in ['codec.c','discovery.c','transport.c']]
for n,f in enumerate(sources):
    obj=a.output/(str(n)+'-'+f.stem+'.o');objects.append(obj)
    subprocess.run([str(cc),'-std=c11','-D_GNU_SOURCE','-Os','-Wall','-Wextra','-Werror',
                    '-I'+str(src/'console'),'-I'+str(src/'src'),'-I'+str(a.native_prefix/'include'),
                    *flags,'-c',str(f),'-o',str(obj)],check=True)
cli_objects=[]
if a.with_cli:
    for f in sorted((src/'src').glob('*.c')):
        obj=a.output/('cli-'+f.stem+'.o');cli_objects.append(obj)
        subprocess.run([str(cc),'-std=c11','-D_GNU_SOURCE','-Os','-Wall','-Wextra','-Werror',
                        *flags,'-c',str(f),'-o',str(obj)],check=True)
sqlite=a.output/'sqlite3.o';objects.append(sqlite)
if not sqlite.exists() or sqlite.stat().st_mtime<a.sqlite.stat().st_mtime:
    subprocess.run([str(cc),'-Os','-DSQLITE_THREADSAFE=0','-DSQLITE_OMIT_LOAD_EXTENSION',
                    '-c',str(a.sqlite),'-o',str(sqlite)],check=True)
undefined=set()
for obj in objects+cli_objects:
    undefined.update(row.split()[-1] for row in subprocess.check_output([str(nm),'-u',str(obj)],text=True).splitlines())
libs={
    'libqmi-glib.so.5':[], 'libqrtr-glib.so.0':[], 'libgio-2.0.so.0':[],
    'libjson-c.so.5':[], 'libubus.so.20261028':[], 'libubox.so.20261127':[],
    'libblobmsg_json.so.20261127':[]}
for sym in sorted(undefined):
    if sym.startswith('qmi_'):lib='libqmi-glib.so.5'
    elif sym.startswith('qrtr_'):lib='libqrtr-glib.so.0'
    elif sym.startswith('g_'):lib='libgio-2.0.so.0'
    elif sym.startswith('json_'):lib='libjson-c.so.5'
    elif sym.startswith('ubus_') or sym.startswith('__ubus_'):lib='libubus.so.20261028'
    elif sym in ('blobmsg_add_json_from_string','blobmsg_format_json_with_cb'):lib='libblobmsg_json.so.20261127'
    elif sym.startswith(('blob_','blobmsg_','avl_','uloop_','ustream_')):lib='libubox.so.20261127'
    else:continue
    libs[lib].append(sym)
for soname,syms in libs.items():
    asm=a.output/(soname+'.S')
    asm.write_text(''.join((f'.data\n.global {s}\n.type {s},%object\n.size {s},8\n{s}: .quad 0\n' if s in ('g_ascii_table','g_utf8_skip')
                           else f'.text\n.global {s}\n.type {s},%function\n{s}: ret\n') for s in syms))
    subprocess.run([str(cc),'-shared','-nostdlib','-Wl,-soname,'+soname,str(asm),'-o',str(a.output/soname)],check=True)
binary=a.output/'ckb01-modemd'
subprocess.run([str(cc),*map(str,objects),'-L'+str(a.output),'-Wl,--no-as-needed',
                *['-l:'+x for x in libs],'-o',str(binary)],check=True)
print(binary)
if cli_objects:
    binary=a.output/'ckb01-modem'
    subprocess.run([str(cc),*map(str,cli_objects),'-L'+str(a.output),'-Wl,--no-as-needed',
                    *['-l:'+x for x in libs],'-o',str(binary)],check=True)
    print(binary)
