import sqlite3,sys
db,task_id,approval_id,protected_id=sys.argv[1:]
con=sqlite3.connect(db)
task=con.execute("select status from tasks where id=?",(task_id,)).fetchone()
approval=con.execute("select status from approvals where id=?",(approval_id,)).fetchone()
protected=con.execute("select status from approvals where id=?",(protected_id,)).fetchone()
print("TASK_STATUS="+str(task[0] if task else None))
print("EXECUTION_APPROVAL="+str(approval[0] if approval else None))
print("PROTECTED_APPROVAL="+str(protected[0] if protected else None))
assert task and task[0]=="completed"
assert approval and approval[0]=="consumed"
assert protected and protected[0]=="executed"
