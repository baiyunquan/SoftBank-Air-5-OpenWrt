#!/bin/sh
# Run on the OEM IPQ Linux. Export SDX55 DIAG EFS files into an archive.
# Usage: sh run_diag_efs_on_sdx55.sh /tmp/diag_efs_read-armv7 /tmp/air5-efs-RUN
set -eu
reader=${1:-/tmp/diag_efs_read-armv7}
output=${2:-/tmp/air5-diag-efs-$(date +%s)-$$}
module=169.254.10.2
case "$output" in /tmp/air5-*) ;; *) echo 'output must begin /tmp/air5-' >&2; exit 1;; esac
case "$output" in *[!a-zA-Z0-9_./-]*) echo 'unsupported output characters' >&2; exit 1;; esac
[ -r "$reader" ] || { echo "reader missing: $reader" >&2; exit 1; }
[ ! -e "$output" ] || { echo "output already exists: $output" >&2; exit 1; }
mkdir -p "$output"

# Establish execution AND retrieval before changing the diagnostic session.
oatprsync -e "$module" "printf SDX55_OK > $output.probe"
oatprsync -g "$module" "$output/probe" "$output.probe"
[ "$(cat "$output/probe")" = SDX55_OK ] || exit 1
oatprsync -p "$module" "$reader" "$output.reader"
oatprsync -e "$module" "chmod 700 $output.reader; sha256sum $output.reader > $output.reader.sha256"
oatprsync -g "$module" "$output/reader.sha256" "$output.reader.sha256"
local_sha=$(sha256sum "$reader" | awk '{print $1}')
module_sha=$(awk '{print $1}' "$output/reader.sha256")
[ "$local_sha" = "$module_sha" ] || { echo 'uploaded reader SHA256 mismatch' >&2; exit 1; }

cat > "$output/run.sh" <<EOF
#!/bin/sh
umask 077
mkdir -p '$output'
{ uname -a; id; cat /proc/sys/kernel/random/boot_id; } > '$output/identity.txt' 2>&1
'$output.reader' -t diag --abi new --proc 0 --timeout 5 --trace '$output/hello.trace' hello > '$output/hello.log' 2>&1
hello_status=\$?
printf '%s\n' "\$hello_status" > '$output/hello.exit'
if [ "\$hello_status" = 0 ]; then
    '$output.reader' -t diag --abi new --proc 0 --timeout 5 --trace '$output/backup.trace' backup / '$output/files' > '$output/backup.log' 2>&1
    printf '%s\n' "\$?" > '$output/backup.exit'
fi
cd '$output' || exit 1
find . -type f ! -name SHA256SUMS -exec sha256sum {} \; > SHA256SUMS
cd /tmp || exit 1
tar -czf '$output.tar.gz' -C '$output' .
archive_status=\$?
if [ "\$archive_status" = 0 ]; then
    sha256sum '$output.tar.gz' > '$output.tar.gz.sha256'
fi
printf '%s\n' "\$archive_status" > '$output.done'
EOF
oatprsync -p "$module" "$output/run.sh" "$output.run.sh"
oatprsync -e "$module" "sh $output.run.sh > $output.launch.log 2>&1 </dev/null &"
echo "SDX55 backup started: $output"
echo "Run directory: $output" > "$output/session.txt"
i=0
while [ "$i" -lt 1200 ]; do
    if oatprsync -g "$module" "$output/done" "$output.done" > "$output/poll.log" 2>&1 && [ -s "$output/done" ]; then
        break
    fi
    i=$((i+1))
    sleep 2
done
[ -s "$output/done" ] || { echo 'No completion marker; preserve session and inspect module' >&2; exit 1; }
[ "$(cat "$output/done")" = 0 ] || { echo 'module archive creation failed' >&2; exit 1; }
oatprsync -g "$module" "$output/archive.tar.gz" "$output.tar.gz"
oatprsync -g "$module" "$output/archive.sha256" "$output.tar.gz.sha256"
module_archive_sha=$(awk '{print $1}' "$output/archive.sha256")
local_archive_sha=$(sha256sum "$output/archive.tar.gz" | awk '{print $1}')
[ "$local_archive_sha" = "$module_archive_sha" ] || { echo 'retrieved archive SHA256 mismatch' >&2; exit 1; }
echo "Archive retrieved and SHA256 matches: $output/archive.tar.gz"
echo "Inspect hello.exit, backup.exit, files.manifest.tsv and logs inside archive."
echo "This is a logical EFS export, not a raw mtd2 image."
