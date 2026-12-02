# Week 8 closeout

Verified on macOS on 30 November 2026. This covers the seven user-interface items in the project tracker.

| ID | Feature | Verified behavior |
| --- | --- | --- |
| 64 | Chat interface | The same conversation can switch between the two Qwen models. Existing streaming, cancellation, and citations remain available. The Knowledge library can open chat scoped to one PDF. |
| 65 | System health dashboard | Shows CPU usage, estimated free RAM, free space on the project volume, and local network status. Refresh can run every 15 seconds while the dashboard is visible. |
| 66 | Live diagnostic results | A dashboard card opens and runs the corresponding detailed diagnostic. Each result shows when it was measured. |
| 67 | Troubleshooting history | One filterable view combines recent checks in the current tab, approved saved cases, and repair audit events. The saved case dataset can be downloaded from History. |
| 68 | Knowledge management | Filter guides by title or URL. Ask from a PDF, update a source, or remove it from the searchable index. The replacement test verified that the existing filename was kept and previous text was removed. |
| 69 | Approval interface | Open repair previews appear under Repair approvals. Each link takes the user to the review. Cancellation revokes its approval token. |
| 70 | Model configuration | The browser remembers the last choice. Refresh models rechecks availability. An unavailable preference falls back to Automatic and can be restored when available. |

The focused regression run passed **182 tests** with **91 deselected**. It covered the Week 8 workspace, model switching, document updates and permissions, diagnostics, resolution, and repair flows. Both installed Qwen models were exercised. This was a targeted run through the affected features.

Safari showed real readings for all four dashboard cards, opened a timestamped CPU result, and displayed all three history sources together. The isolated SQLite repair accepted a preview, refused unapproved execution, and refused the canceled approval token. Browser history records only the check label, status, and time from completed diagnostic runs in the tab. The dashboard's background readings are excluded from that history.

Native Windows verification remains deferred.
