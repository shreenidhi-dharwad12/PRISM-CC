#!/bin/bash
# k3s server on the control node. Traefik (ingress), ServiceLB, local-path storage,
# metrics-server and the embedded NetworkPolicy controller stay enabled.
set -euxo pipefail
hostnamectl set-hostname ${node_name}
apt-get update -y && apt-get install -y jq && (snap install aws-cli --classic || true)
# PSI must be on for the counter-free signals (/proc/pressure)
if [ ! -e /proc/pressure/cpu ]; then
  sed -i 's/GRUB_CMDLINE_LINUX="/GRUB_CMDLINE_LINUX="psi=1 /' /etc/default/grub && update-grub && reboot
fi
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="${k3s_version}" K3S_TOKEN="${token}" sh -s - server \
  --node-name ${node_name} \
  --node-label prism.lab/role=control \
  --node-label prism.lab/instance-type=${instance_type} \
  --node-taint prism.lab/control=true:NoSchedule \
  --secrets-encryption \
  --write-kubeconfig-mode 0600
