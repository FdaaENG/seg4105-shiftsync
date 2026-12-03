# Single source of truth for the ShiftSync data model (schema-on-write, relational)
# column: (name, type, key, nullable, description)   key in {"PK","FK","UK","",...}
T = {}
def table(name, store, purpose, cols, extra=None):
    T[name] = dict(store=store, purpose=purpose, cols=cols, extra=extra or [])

table("STORE","D1","A physical store of the chain (3 rows).",[
 ("store_id","INTEGER","PK",False,"Surrogate key."),
 ("store_name","VARCHAR(80)","UK",False,"Store name, e.g. 'Downtown Pharmacy'."),
 ("address","VARCHAR(200)","",True,"Street address."),
 ("timezone","VARCHAR(40)","",False,"IANA time zone, used for shift times and notifications."),
])
table("ROLE","D1","Job roles and skills that a shift can require.",[
 ("role_id","INTEGER","PK",False,"Surrogate key."),
 ("role_name","VARCHAR(50)","UK",False,"Pharmacist, Pharmacy Technician, Cashier, Stock Clerk, Shift Lead."),
 ("requires_license","BOOLEAN","",False,"TRUE if a professional licence is needed (e.g. pharmacist)."),
])
table("IMPORT_BATCH","D1","Audit record of each HR/Payroll import run (process 1.0).",[
 ("batch_id","INTEGER","PK",False,"Surrogate key."),
 ("source_file","VARCHAR(200)","",False,"Name of the CSV/API extract that was imported."),
 ("started_at","TIMESTAMP","",False,"Import start time."),
 ("finished_at","TIMESTAMP","",True,"Import end time (NULL while running)."),
 ("rows_read","INTEGER","",False,"Rows read from the extract."),
 ("rows_loaded","INTEGER","",False,"Rows that passed validation and were loaded."),
 ("rows_rejected","INTEGER","",False,"Rows rejected by validation."),
 ("status","VARCHAR(10)","",False,"RUNNING, SUCCESS, PARTIAL or FAILED."),
])
table("IMPORT_ERROR","D1","One row per rejected record or field, so HR data problems can be corrected.",[
 ("error_id","INTEGER","PK",False,"Surrogate key."),
 ("batch_id","INTEGER","FK",False,"Import batch that produced the error (IMPORT_BATCH)."),
 ("source_row","INTEGER","",False,"Row number in the source extract."),
 ("field_name","VARCHAR(50)","",True,"Offending field."),
 ("error_code","VARCHAR(30)","",False,"e.g. MISSING_EMAIL, UNKNOWN_ROLE, DUPLICATE_ID, BAD_HOURS."),
 ("message","VARCHAR(200)","",False,"Human-readable explanation."),
 ("raw_value","VARCHAR(200)","",True,"Original value as received."),
])
table("EMPLOYEE","D1","Employees (and managers) of the chain, loaded from HR/Payroll.",[
 ("employee_id","INTEGER","PK",False,"Surrogate key."),
 ("hr_employee_id","VARCHAR(20)","UK",False,"Employee number in the HR/Payroll system (import match key)."),
 ("store_id","INTEGER","FK",False,"Home store (STORE)."),
 ("first_name","VARCHAR(50)","",False,"Given name."),
 ("last_name","VARCHAR(50)","",False,"Family name."),
 ("email","VARCHAR(120)","UK",False,"Used for login and email notifications."),
 ("phone","VARCHAR(20)","",True,"Used for SMS notifications."),
 ("hire_date","DATE","",False,"Date of hire."),
 ("employment_status","VARCHAR(12)","",False,"ACTIVE, ON_LEAVE or TERMINATED."),
 ("contract_type","VARCHAR(12)","",False,"FULL_TIME, PART_TIME or CASUAL."),
 ("contract_hours_week","DECIMAL(4,1)","",False,"Contracted weekly hours; hours above this count toward overtime."),
 ("max_weekly_hours","DECIMAL(4,1)","",False,"Hard upper limit of weekly hours (labour law / contract)."),
 ("hourly_rate","DECIMAL(7,2)","",True,"Used only for overtime-cost reporting; restricted access."),
 ("app_role","VARCHAR(10)","",False,"EMPLOYEE or MANAGER (access level in ShiftSync)."),
 ("notify_channel","VARCHAR(5)","",False,"Preferred channel: EMAIL, SMS or PUSH."),
 ("last_batch_id","INTEGER","FK",True,"Import batch that last created or updated the row (IMPORT_BATCH)."),
])
table("EMPLOYEE_ROLE","D1","Which roles/skills each employee can work (many-to-many link).",[
 ("employee_id","INTEGER","PK, FK",False,"Employee (EMPLOYEE)."),
 ("role_id","INTEGER","PK, FK",False,"Role (ROLE)."),
 ("is_primary","BOOLEAN","",False,"TRUE for the employee's main role."),
 ("license_number","VARCHAR(30)","",True,"Professional licence number, if required."),
 ("license_expiry","DATE","",True,"Licence expiry; expired licences block pharmacist assignments."),
])
table("AVAILABILITY","D2","Recurring weekly availability submitted by employees.",[
 ("availability_id","INTEGER","PK",False,"Surrogate key."),
 ("employee_id","INTEGER","FK",False,"Employee (EMPLOYEE)."),
 ("day_of_week","SMALLINT","",False,"1 = Monday ... 7 = Sunday."),
 ("start_time","TIME","",False,"Start of the time window."),
 ("end_time","TIME","",False,"End of the time window."),
 ("availability_type","VARCHAR(12)","",False,"AVAILABLE, PREFERRED or UNAVAILABLE."),
 ("effective_from","DATE","",False,"First date the rule applies."),
 ("effective_to","DATE","",True,"Last date the rule applies (NULL = open-ended)."),
 ("submitted_at","TIMESTAMP","",False,"When the employee submitted it."),
])
table("TIME_OFF_REQUEST","D2","Time-off requests and the manager's decision.",[
 ("request_id","INTEGER","PK",False,"Surrogate key."),
 ("employee_id","INTEGER","FK",False,"Requesting employee (EMPLOYEE)."),
 ("start_date","DATE","",False,"First day off."),
 ("end_date","DATE","",False,"Last day off (>= start_date)."),
 ("reason_type","VARCHAR(12)","",False,"VACATION, SICK, PERSONAL or OTHER."),
 ("status","VARCHAR(10)","",False,"PENDING, APPROVED or REJECTED. Only APPROVED requests become hard constraints."),
 ("submitted_at","TIMESTAMP","",False,"Submission time."),
 ("decided_by","INTEGER","FK",True,"Manager who decided (EMPLOYEE)."),
 ("decided_at","TIMESTAMP","",True,"Decision time."),
])
table("SHIFT_DEFINITION","D4","Reusable shift types per store (e.g. Opening, Mid, Closing).",[
 ("shift_def_id","INTEGER","PK",False,"Surrogate key."),
 ("store_id","INTEGER","FK",False,"Store (STORE)."),
 ("shift_name","VARCHAR(40)","",False,"e.g. 'Opening 08:00-16:00'."),
 ("start_time","TIME","",False,"Shift start."),
 ("end_time","TIME","",False,"Shift end (may be after midnight)."),
 ("paid_hours","DECIMAL(4,2)","",False,"Paid hours after unpaid break; used for weekly-hour and overtime constraints."),
 ("is_late_shift","BOOLEAN","",False,"TRUE for late/closing shifts (fairness objective)."),
],[("UNIQUE","(store_id, shift_name)")])
table("STAFFING_REQUIREMENT","D3","How many people of each role a store needs per shift.",[
 ("requirement_id","INTEGER","PK",False,"Surrogate key."),
 ("store_id","INTEGER","FK",False,"Store (STORE)."),
 ("shift_def_id","INTEGER","FK",False,"Shift (SHIFT_DEFINITION)."),
 ("role_id","INTEGER","FK",False,"Required role (ROLE)."),
 ("day_of_week","SMALLINT","",False,"1 = Monday ... 7 = Sunday."),
 ("week_start_date","DATE","",True,"Specific week this applies to; NULL = default weekly pattern."),
 ("min_staff","SMALLINT","",False,"Minimum headcount (hard constraint)."),
 ("max_staff","SMALLINT","",True,"Maximum headcount, if any."),
])
table("SCHEDULING_RULE","D4","Hard and soft scheduling rules (labour law, company policy, goals).",[
 ("rule_id","INTEGER","PK",False,"Surrogate key."),
 ("store_id","INTEGER","FK",True,"Store the rule applies to; NULL = all stores."),
 ("rule_code","VARCHAR(30)","",False,"MAX_WEEKLY_HOURS, MIN_REST_HOURS, MAX_CONSEC_DAYS, FAIR_WEEKENDS, FAIR_LATE_SHIFTS, MIN_OVERTIME."),
 ("rule_class","VARCHAR(4)","",False,"HARD (never broken) or SOFT (optimized)."),
 ("rule_value","DECIMAL(6,2)","",True,"Numeric limit, e.g. 11 (rest hours)."),
 ("weight","INTEGER","",True,"Objective weight for SOFT rules."),
 ("source","VARCHAR(30)","",False,"LABOUR_LAW, CONTRACT or COMPANY_POLICY."),
 ("is_active","BOOLEAN","",False,"Rule currently enforced."),
])
table("SCHEDULE","D5","One weekly schedule per store and version (draft, then published).",[
 ("schedule_id","INTEGER","PK",False,"Surrogate key."),
 ("store_id","INTEGER","FK",False,"Store (STORE)."),
 ("week_start_date","DATE","",False,"Monday of the scheduled week."),
 ("version_no","SMALLINT","",False,"Increases each time the solver is re-run."),
 ("status","VARCHAR(10)","",False,"DRAFT, PUBLISHED or ARCHIVED."),
 ("solver_status","VARCHAR(10)","",True,"OPTIMAL, FEASIBLE or INFEASIBLE (CP-SAT result)."),
 ("solver_runtime_sec","DECIMAL(7,2)","",True,"Solve time; evidence for the under-5-minutes criterion."),
 ("objective_value","DECIMAL(12,2)","",True,"Value of the soft-goal objective."),
 ("generated_at","TIMESTAMP","",True,"Generation time."),
 ("published_by","INTEGER","FK",True,"Manager who published it (EMPLOYEE)."),
 ("published_at","TIMESTAMP","",True,"Publication time."),
],[("UNIQUE","(store_id, week_start_date, version_no)")])
table("SHIFT_ASSIGNMENT","D5","An employee assigned to a shift and role on a date.",[
 ("assignment_id","INTEGER","PK",False,"Surrogate key."),
 ("schedule_id","INTEGER","FK",False,"Schedule (SCHEDULE)."),
 ("employee_id","INTEGER","FK",False,"Assigned employee (EMPLOYEE)."),
 ("shift_def_id","INTEGER","FK",False,"Shift type (SHIFT_DEFINITION)."),
 ("role_id","INTEGER","FK",False,"Role worked on this shift (ROLE)."),
 ("shift_date","DATE","",False,"Calendar date of the shift."),
 ("source","VARCHAR(7)","",False,"SOLVER or MANUAL (manager edit)."),
],[("UNIQUE","(schedule_id, employee_id, shift_date, shift_def_id)")])
table("SWAP_REQUEST","D6","Requests to swap or hand over a shift, approved by a manager.",[
 ("swap_id","INTEGER","PK",False,"Surrogate key."),
 ("assignment_id","INTEGER","FK",False,"Shift to be given up (SHIFT_ASSIGNMENT)."),
 ("requester_id","INTEGER","FK",False,"Employee asking (EMPLOYEE)."),
 ("target_employee_id","INTEGER","FK",True,"Proposed replacement; NULL = open to anyone eligible (EMPLOYEE)."),
 ("status","VARCHAR(10)","",False,"PENDING, APPROVED, REJECTED or CANCELLED."),
 ("requested_at","TIMESTAMP","",False,"Request time."),
 ("decided_by","INTEGER","FK",True,"Manager who decided (EMPLOYEE)."),
 ("decided_at","TIMESTAMP","",True,"Decision time."),
])

CHECKS = {
 "ROLE": [],
 "EMPLOYEE":[("employment_status","IN ('ACTIVE','ON_LEAVE','TERMINATED')"),("contract_type","IN ('FULL_TIME','PART_TIME','CASUAL')"),("app_role","IN ('EMPLOYEE','MANAGER')"),("notify_channel","IN ('EMAIL','SMS','PUSH')"),("max_weekly_hours","> 0 AND max_weekly_hours >= contract_hours_week")],
 "AVAILABILITY":[("day_of_week","BETWEEN 1 AND 7"),("availability_type","IN ('AVAILABLE','PREFERRED','UNAVAILABLE')"),("end_time","> start_time")],
 "TIME_OFF_REQUEST":[("status","IN ('PENDING','APPROVED','REJECTED')"),("reason_type","IN ('VACATION','SICK','PERSONAL','OTHER')"),("end_date",">= start_date")],
 "STAFFING_REQUIREMENT":[("day_of_week","BETWEEN 1 AND 7"),("min_staff",">= 0")],
 "SCHEDULING_RULE":[("rule_class","IN ('HARD','SOFT')"),("source","IN ('LABOUR_LAW','CONTRACT','COMPANY_POLICY')")],
 "SCHEDULE":[("status","IN ('DRAFT','PUBLISHED','ARCHIVED')")],
 "SHIFT_ASSIGNMENT":[("source","IN ('SOLVER','MANUAL')")],
 "SWAP_REQUEST":[("status","IN ('PENDING','APPROVED','REJECTED','CANCELLED')")],
 "IMPORT_BATCH":[("status","IN ('RUNNING','SUCCESS','PARTIAL','FAILED')")],
}
# FK targets: (table, column) -> parent table
FK = {
 ("IMPORT_ERROR","batch_id"):"IMPORT_BATCH",
 ("EMPLOYEE","store_id"):"STORE",("EMPLOYEE","last_batch_id"):"IMPORT_BATCH",
 ("EMPLOYEE_ROLE","employee_id"):"EMPLOYEE",("EMPLOYEE_ROLE","role_id"):"ROLE",
 ("AVAILABILITY","employee_id"):"EMPLOYEE",
 ("TIME_OFF_REQUEST","employee_id"):"EMPLOYEE",("TIME_OFF_REQUEST","decided_by"):"EMPLOYEE",
 ("SHIFT_DEFINITION","store_id"):"STORE",
 ("STAFFING_REQUIREMENT","store_id"):"STORE",("STAFFING_REQUIREMENT","shift_def_id"):"SHIFT_DEFINITION",("STAFFING_REQUIREMENT","role_id"):"ROLE",
 ("SCHEDULING_RULE","store_id"):"STORE",
 ("SCHEDULE","store_id"):"STORE",("SCHEDULE","published_by"):"EMPLOYEE",
 ("SHIFT_ASSIGNMENT","schedule_id"):"SCHEDULE",("SHIFT_ASSIGNMENT","employee_id"):"EMPLOYEE",("SHIFT_ASSIGNMENT","shift_def_id"):"SHIFT_DEFINITION",("SHIFT_ASSIGNMENT","role_id"):"ROLE",
 ("SWAP_REQUEST","assignment_id"):"SHIFT_ASSIGNMENT",("SWAP_REQUEST","requester_id"):"EMPLOYEE",("SWAP_REQUEST","target_employee_id"):"EMPLOYEE",("SWAP_REQUEST","decided_by"):"EMPLOYEE",
}
ORDER = ["STORE","ROLE","IMPORT_BATCH","IMPORT_ERROR","EMPLOYEE","EMPLOYEE_ROLE","AVAILABILITY","TIME_OFF_REQUEST","SHIFT_DEFINITION","STAFFING_REQUIREMENT","SCHEDULING_RULE","SCHEDULE","SHIFT_ASSIGNMENT","SWAP_REQUEST"]
assert set(ORDER)==set(T)
