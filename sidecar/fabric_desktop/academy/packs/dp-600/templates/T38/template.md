# T38 Security design matrix

Objectives 1.1.1 (workspace-level access controls) and 1.1.3 (row, column, object and file-level access). Native local: a planning document. Nothing is granted or enforced here; roles take effect only when you set them up in Fabric or Power BI.

## 1. Workspace roles

Assign roles to groups rather than people where you can. Someone in several groups gets the highest permission among their roles.

| Workspace | Group | Role (Admin / Member / Contributor / Viewer) | Why this role and not a lower one |
| --- | --- | --- | --- |
| | | | |

Reminders from the role table on Learn:
- Only Admin can update or delete the workspace, add or remove admins, create a workspace identity, or connect the workspace to Git.
- Member can add people with the same or lower permissions and allow resharing.
- Contributor can create, change and run items (notebooks, pipelines, warehouses, lakehouses) but can't add people.
- Viewer can read through the SQL analytics endpoint (ReadData) but can't read lakehouse data through OneLake APIs, Spark or the Lakehouse explorer (ReadAll).

## 2. Item permissions

| Item | Group | Permission (Read, ReadData, ReadAll, Build, Write, Reshare) | Why |
| --- | --- | --- | --- |
| | | | |

## 3. Row-level security

| Role | Table | Filter rule (plain words) | Static or dynamic (by user) | Members (groups) |
| --- | --- | --- | --- | --- |
| | | | | |

Where the rule lives: semantic model, warehouse or SQL analytics endpoint, or OneLake security. Note that RLS defined at the SQL analytics endpoint makes a Direct Lake on SQL model fall back to DirectQuery for that table (see T50).

## 4. Column and object-level security

| Object | Hidden from | Method (OLS in the model, column-level security in the warehouse, dynamic data masking) |
| --- | --- | --- |
| | | |

## 5. Files and folders (OneLake)

| Lakehouse / folder | Group | Access | Method |
| --- | --- | --- | --- |
| | | | |

## Test plan

| Test user (group) | Expect to see | Expect not to see | Checked on (date) |
| --- | --- | --- | --- |
| | | | |

## Sources

- [Roles in workspaces in Microsoft Fabric](https://learn.microsoft.com/en-us/fabric/fundamentals/roles-workspaces)
- [Row-level security in Fabric data warehousing](https://learn.microsoft.com/en-us/fabric/data-warehouse/row-level-security)
- [How Direct Lake works: DirectQuery fallback](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-how-it-works)
