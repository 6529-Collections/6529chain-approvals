#!/usr/bin/env bash
# Installs the pinned Foundry release on a GitHub runner, without foundryup.
#
# foundryup picks its own latest version when none is set and can skip a missing attestation, so
# the same workflow could run different installer code on different days. This script downloads
# one release archive by its exact URL, compares its SHA-256 with the value pinned below, and
# stops when they differ.
#
# To move to another release, change VERSION and the three digests together. Each digest is the
# `digest` GitHub publishes for the asset:
#   gh api repos/foundry-rs/foundry/releases/tags/VERSION --jq '.assets[] | [.name, .digest] | @tsv'
# and the release's own NAME.sha256 file gives the same value.
set -euo pipefail

VERSION=v1.7.1

case "${RUNNER_OS}-${RUNNER_ARCH}" in
  Linux-X64)
    ASSET="foundry_${VERSION}_linux_amd64.tar.gz"
    SHA256=cf7e688ed0c4c48adffca788b496076e31060b67ac5afe1e43dbb5499c20c88b
    ;;
  macOS-ARM64)
    ASSET="foundry_${VERSION}_darwin_arm64.tar.gz"
    SHA256=eacdc67718fac857cad9e19c7f6729dd80de731d09df81856391d093cfcab547
    ;;
  Windows-X64)
    ASSET="foundry_${VERSION}_win32_amd64.zip"
    SHA256=6d41121b4bbb809845821c903619cfee75ed364f2bdc58a6787c9b0454114537
    ;;
  *)
    echo "no Foundry release is pinned for ${RUNNER_OS} ${RUNNER_ARCH}" >&2
    exit 1
    ;;
esac

DIR="${RUNNER_TEMP}/foundry-${VERSION}"
mkdir -p "${DIR}/bin"

# A release download can time out (a 504 on 5 December 2026 failed a nightly job), so curl tries
# again, six times in all. A wrong digest is never retried.
curl --fail --silent --show-error --location \
  --retry 5 --retry-delay 20 --retry-all-errors \
  --output "${DIR}/${ASSET}" \
  "https://github.com/foundry-rs/foundry/releases/download/${VERSION}/${ASSET}"

# The archive goes in on standard input. Given a file name with a backslash in it, as a Windows
# runner's temporary directory has, sha256sum escapes the name and puts a backslash before the
# digest.
if command -v sha256sum > /dev/null; then
  GOT=$(sha256sum < "${DIR}/${ASSET}" | cut -d' ' -f1)
else
  GOT=$(shasum -a 256 < "${DIR}/${ASSET}" | cut -d' ' -f1)
fi
if [ "${GOT}" != "${SHA256}" ]; then
  echo "${ASSET} hashes to ${GOT}, and the pinned SHA-256 is ${SHA256}: stop" >&2
  exit 1
fi

# Only the Windows archive is a zip. Git Bash on a Windows runner does not always have unzip: the
# image windows-2025-vs2026 of version 20261207.335 came without it on 11 December 2026. Its tar
# is GNU tar, which reads no zip. Windows' own tar is bsdtar, which does, and every Windows
# runner has it. So the same tool unpacks the zip on every image.
case "${ASSET}" in
  *.zip) "${SYSTEMROOT}/System32/tar.exe" -xf "${DIR}/${ASSET}" -C "${DIR}/bin" ;;
  *) tar -xzf "${DIR}/${ASSET}" -C "${DIR}/bin" ;;
esac

if command -v cygpath > /dev/null; then
  cygpath -w "${DIR}/bin" >> "${GITHUB_PATH}"
else
  echo "${DIR}/bin" >> "${GITHUB_PATH}"
fi

"${DIR}/bin/forge" --version
"${DIR}/bin/forge" --version | grep -q "Version: ${VERSION#v}" || {
  echo "the installed forge is not ${VERSION}: stop" >&2
  exit 1
}
