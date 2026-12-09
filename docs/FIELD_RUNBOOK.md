# Field containment runbook (apply on the field box, not the dev box)

This runbook implements plan item 1: make the actuator unreachable until the trust infrastructure in `field-hardening-next-plan.md` items 3–4 is live. Nothing here changes application code.

## 1. Block STMP writes

PowerShell (Windows field box):

```powershell
New-NetFirewallRule -DisplayName 'ATST-STMP-BLOCK' -Direction Outbound -Protocol UDP -RemotePort 5000 -Action Block
Get-NetFirewallRule -DisplayName 'ATST-STMP-BLOCK' | Select-Object Name,Enabled,Direction,Action
```

Linux:

```bash
sudo iptables -A OUTPUT -p udp --dport 5000 -j DROP
sudo iptables -S OUTPUT
```

Adjust the port if `NTCIP_STMP_PORT` is not 5000.

## 2. Optional: block SNMP too

Only do this if loop sensing is not needed. Keep UDP 161 open read-only if SNMP loop presence is used.

```powershell
New-NetFirewallRule -DisplayName 'ATST-SNMP-BLOCK' -Direction Outbound -Protocol UDP -RemotePort 161 -Action Block
```

## 3. Verify the actuator is unreachable

From the field box, with the controller IP from `NTCIP_CONTROLLER_IP`:

```powershell
$env:PYTHONPATH='src'
python -c "from adaptive_traffic.adapters.ntcip_stmp import NTCIP1202STMPAdapter; from adaptive_traffic.core.ports.ntcip_port import NTCIPCycleConfig, NTCIPPhaseTiming; a=NTCIP1202STMPAdapter({'ntcip_controller_ip':'<controller-ip>','ntcip_timeout':1.0,'ntcip_max_retries':1}); cfg=NTCIPCycleConfig(120,0,[NTCIPPhaseTiming(1,30,5,85)]); print('SET returned:', a.set_phase_timing(cfg))"
```

Expected: `SET returned: False` (timeout/no valid response). Then read the controller timing from its maintenance terminal; bytes must be unchanged before and after.

## 4. Rollback

Remove the rule only after Sigstore signing and SNMPv3 validation (plan items 3–4) pass their done-gates:

```powershell
Remove-NetFirewallRule -DisplayName 'ATST-STMP-BLOCK'
```
