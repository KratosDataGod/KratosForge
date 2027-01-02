# Group Policy templates

`KratosForge.admx` and `en-US/KratosForge.adml` describe the KratosForge policy settings for Group Policy and Intune. They're generated from `sidecar/fabric_desktop/policy_schema.py`, which describes every key in `app_settings.POLICY_KEYS`, so don't edit them by hand. To regenerate them after a setting changes:

```
python -m fabric_desktop.policy_schema
```

`sidecar/tests/test_policy_schema.py` fails in these cases:
- a setting the app reads has no description;
- a description names a setting the app doesn't read;
- a setting is missing from the ADMX;
- these files differ from what the generator writes.

## What the templates set

Every policy is a **Computer** policy. It writes `HKLM\Software\Policies\KratosBI\KratosForge`, and the value name is the policy file's key. There are no User policies, by design: the app, its schedules (including ones that run while the person is signed out) and an agent on a server all read one machine-wide key, so every account on the PC gets the same settings. Group Policy and Intune show each setting by a written name. The value name, which is the policy file's key, is at the end of its help text:
- **On/off settings:** a DWORD, 1 or 0.
- **Numbers:** a DWORD within the setting's limits.
- **Choices and text:** a string.
- **Lists:** a subkey named after the setting, with one string value per item.

Three settings hold structured values, `platform`, `incident_sla` and `editor_key_overrides`, and the shell reads `engine_folder` only from `policy.json` itself. A template can't set them, so they stay in `policy.json` ([Enterprise install](../../docs/enterprise-install.md)).

KratosForge reads only the HKLM key, never HKCU. A value set here wins over the same key in `policy.json`. A value of the wrong type is ignored and listed under **Settings > Help and about**. When the account using the PC can change the key, the app warns. Unless only SYSTEM and Administrators could have written the key (its owner and permissions, as Group Policy leaves them), the app ignores the settings that widen what it trusts (`fabric_view_sign_in_hosts`, `dbconnect_index_url`, `snowpark_index_url`, `notebook_package_folder`, `client_id`, `telemetry_connection_string`, `support_url`, `audit_retention_days`, `receipt_retention_days`, `sign_in_tenant`, `platform`, `lineage_hosts`, `wh_monitoring_auto` and `sql_temp_dir`, and the shell's `engine_download_url`); the key's restrictions still apply. List items are numbered values (`1`, `2`, ...), which is what the templates write.

## Import

- **Group Policy (domain):** copy `KratosForge.admx` to `\\<domain>\SYSVOL\<domain>\Policies\PolicyDefinitions\` and `en-US\KratosForge.adml` to its `en-US` folder (the central store). The settings then appear under **Computer Configuration > Policies > Administrative Templates > KratosForge**.
- **One PC:** copy them to `C:\Windows\PolicyDefinitions\` and `C:\Windows\PolicyDefinitions\en-US\`, then open `gpedit.msc`.
- **Intune:** go to **Devices > Configuration > Import ADMX**. Upload `KratosForge.admx` with `KratosForge.adml`, then create a profile from **Templates > Imported Administrative templates**.
