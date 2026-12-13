#!/bin/bash
# k3s agent: experiment nodes run only target/neighbour pods; the load-generator node only load jobs.
set -euxo pipefail
hostnamectl set-hostname ${node_name}
if [ ! -e /proc/pressure/cpu ]; then
  sed -i 's/GRUB_CMDLINE_LINUX="/GRUB_CMDLINE_LINUX="psi=1 /' /etc/default/grub && update-grub && reboot
fi
# wait for the server API
until curl -ks https://${server_ip}:6443/ping >/dev/null; do sleep 5; done
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="${k3s_version}" K3S_URL="https://${server_ip}:6443" K3S_TOKEN="${token}" sh -s - agent \
  --node-name ${node_name} \
  --node-label prism.lab/role=${role} \
  --node-label prism.lab/instance-type=${instance_type}
