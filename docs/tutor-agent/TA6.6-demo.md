# Isolated TA6.6 demo

For ordinary development use [localhost:5173](TA6.6-manual-test.md). This optional demo creates two local Postgres databases with synthetic accounts and no live model. Keep draft materials away from students.

From `backend/` with local PostgreSQL running and frontend dependencies installed

```powershell
..\venv\Scripts\python.exe ta66_demo.py start
```

Open [Group A](http://localhost:5181) or [Group B](http://localhost:5182). Append `--group B` to start only B. Add `--stand-in` for simulated planner timing. Rules or stand-ins can verify the UI and routing. They cannot establish live teaching quality.

Choose **Singly Linked List → Stress-Free**. Use the demo-only password `demo-learner` with one account below. For exact clicks run `..\venv\Scripts\python.exe ta66_demo.py clicks` in a second backend shell.

| Account | Try | Expected |
|---|---|---|
| `beginner@demo.example.com` | First two wrong | Early stop and short arrow practice |
| `intermediate@demo.example.com` | D2 wrong, D2a right, others right | Pointer movement is worth checking |
| `advanced@demo.example.com` | All right | Independent Unit 5 check |
| `direct@demo.example.com` | Skip to Unit 5 | Direct lesson access |

Stop with Ctrl+C. Progress persists. Only if explicitly clearing demo data, use `reset --group A --learner 2` on this script for that one learner. `remove` deletes both demo databases after stopping. Neither action belongs to a routine check.
