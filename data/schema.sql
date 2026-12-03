-- ShiftSync relational schema (schema-on-write). Portable SQL: runs on SQLite (prototype/tests)
-- and PostgreSQL (target; replace 'INTEGER PRIMARY KEY' with 'INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY').
PRAGMA foreign_keys = ON;

-- A physical store of the chain (3 rows).  [DFD store D1]
CREATE TABLE STORE (
  store_id INTEGER PRIMARY KEY,
  store_name VARCHAR(80) NOT NULL UNIQUE,
  address VARCHAR(200),
  timezone VARCHAR(40) NOT NULL
);

-- Job roles and skills that a shift can require.  [DFD store D1]
CREATE TABLE ROLE (
  role_id INTEGER PRIMARY KEY,
  role_name VARCHAR(50) NOT NULL UNIQUE,
  requires_license BOOLEAN NOT NULL
);

-- Audit record of each HR/Payroll import run (process 1.0).  [DFD store D1]
CREATE TABLE IMPORT_BATCH (
  batch_id INTEGER PRIMARY KEY,
  source_file VARCHAR(200) NOT NULL,
  started_at TIMESTAMP NOT NULL,
  finished_at TIMESTAMP,
  rows_read INTEGER NOT NULL,
  rows_loaded INTEGER NOT NULL,
  rows_rejected INTEGER NOT NULL,
  status VARCHAR(10) NOT NULL,
  CHECK (status IN ('RUNNING','SUCCESS','PARTIAL','FAILED'))
);

-- One row per rejected record or field, so HR data problems can be corrected.  [DFD store D1]
CREATE TABLE IMPORT_ERROR (
  error_id INTEGER PRIMARY KEY,
  batch_id INTEGER NOT NULL,
  source_row INTEGER NOT NULL,
  field_name VARCHAR(50),
  error_code VARCHAR(30) NOT NULL,
  message VARCHAR(200) NOT NULL,
  raw_value VARCHAR(200),
  FOREIGN KEY (batch_id) REFERENCES IMPORT_BATCH(batch_id)
);

-- Employees (and managers) of the chain, loaded from HR/Payroll.  [DFD store D1]
CREATE TABLE EMPLOYEE (
  employee_id INTEGER PRIMARY KEY,
  hr_employee_id VARCHAR(20) NOT NULL UNIQUE,
  store_id INTEGER NOT NULL,
  first_name VARCHAR(50) NOT NULL,
  last_name VARCHAR(50) NOT NULL,
  email VARCHAR(120) NOT NULL UNIQUE,
  phone VARCHAR(20),
  hire_date DATE NOT NULL,
  employment_status VARCHAR(12) NOT NULL,
  contract_type VARCHAR(12) NOT NULL,
  contract_hours_week DECIMAL(4,1) NOT NULL,
  max_weekly_hours DECIMAL(4,1) NOT NULL,
  hourly_rate DECIMAL(7,2),
  app_role VARCHAR(10) NOT NULL,
  notify_channel VARCHAR(5) NOT NULL,
  last_batch_id INTEGER,
  FOREIGN KEY (store_id) REFERENCES STORE(store_id),
  FOREIGN KEY (last_batch_id) REFERENCES IMPORT_BATCH(batch_id),
  CHECK (employment_status IN ('ACTIVE','ON_LEAVE','TERMINATED')),
  CHECK (contract_type IN ('FULL_TIME','PART_TIME','CASUAL')),
  CHECK (app_role IN ('EMPLOYEE','MANAGER')),
  CHECK (notify_channel IN ('EMAIL','SMS','PUSH')),
  CHECK (max_weekly_hours > 0 AND max_weekly_hours >= contract_hours_week)
);

-- Which roles/skills each employee can work (many-to-many link).  [DFD store D1]
CREATE TABLE EMPLOYEE_ROLE (
  employee_id INTEGER NOT NULL,
  role_id INTEGER NOT NULL,
  is_primary BOOLEAN NOT NULL,
  license_number VARCHAR(30),
  license_expiry DATE,
  PRIMARY KEY (employee_id, role_id),
  FOREIGN KEY (employee_id) REFERENCES EMPLOYEE(employee_id),
  FOREIGN KEY (role_id) REFERENCES ROLE(role_id)
);

-- Recurring weekly availability submitted by employees.  [DFD store D2]
CREATE TABLE AVAILABILITY (
  availability_id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL,
  day_of_week SMALLINT NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  availability_type VARCHAR(12) NOT NULL,
  effective_from DATE NOT NULL,
  effective_to DATE,
  submitted_at TIMESTAMP NOT NULL,
  FOREIGN KEY (employee_id) REFERENCES EMPLOYEE(employee_id),
  CHECK (day_of_week BETWEEN 1 AND 7),
  CHECK (availability_type IN ('AVAILABLE','PREFERRED','UNAVAILABLE')),
  CHECK (end_time > start_time)
);

-- Time-off requests and the manager's decision.  [DFD store D2]
CREATE TABLE TIME_OFF_REQUEST (
  request_id INTEGER PRIMARY KEY,
  employee_id INTEGER NOT NULL,
  start_date DATE NOT NULL,
  end_date DATE NOT NULL,
  reason_type VARCHAR(12) NOT NULL,
  status VARCHAR(10) NOT NULL,
  submitted_at TIMESTAMP NOT NULL,
  decided_by INTEGER,
  decided_at TIMESTAMP,
  FOREIGN KEY (employee_id) REFERENCES EMPLOYEE(employee_id),
  FOREIGN KEY (decided_by) REFERENCES EMPLOYEE(employee_id),
  CHECK (status IN ('PENDING','APPROVED','REJECTED')),
  CHECK (reason_type IN ('VACATION','SICK','PERSONAL','OTHER')),
  CHECK (end_date >= start_date)
);

-- Reusable shift types per store (e.g. Opening, Mid, Closing).  [DFD store D4]
CREATE TABLE SHIFT_DEFINITION (
  shift_def_id INTEGER PRIMARY KEY,
  store_id INTEGER NOT NULL,
  shift_name VARCHAR(40) NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  paid_hours DECIMAL(4,2) NOT NULL,
  is_late_shift BOOLEAN NOT NULL,
  FOREIGN KEY (store_id) REFERENCES STORE(store_id),
  UNIQUE (store_id, shift_name)
);

-- How many people of each role a store needs per shift.  [DFD store D3]
CREATE TABLE STAFFING_REQUIREMENT (
  requirement_id INTEGER PRIMARY KEY,
  store_id INTEGER NOT NULL,
  shift_def_id INTEGER NOT NULL,
  role_id INTEGER NOT NULL,
  day_of_week SMALLINT NOT NULL,
  week_start_date DATE,
  min_staff SMALLINT NOT NULL,
  max_staff SMALLINT,
  FOREIGN KEY (store_id) REFERENCES STORE(store_id),
  FOREIGN KEY (shift_def_id) REFERENCES SHIFT_DEFINITION(shift_def_id),
  FOREIGN KEY (role_id) REFERENCES ROLE(role_id),
  CHECK (day_of_week BETWEEN 1 AND 7),
  CHECK (min_staff >= 0)
);

-- Hard and soft scheduling rules (labour law, company policy, goals).  [DFD store D4]
CREATE TABLE SCHEDULING_RULE (
  rule_id INTEGER PRIMARY KEY,
  store_id INTEGER,
  rule_code VARCHAR(30) NOT NULL,
  rule_class VARCHAR(4) NOT NULL,
  rule_value DECIMAL(6,2),
  weight INTEGER,
  source VARCHAR(30) NOT NULL,
  is_active BOOLEAN NOT NULL,
  FOREIGN KEY (store_id) REFERENCES STORE(store_id),
  CHECK (rule_class IN ('HARD','SOFT')),
  CHECK (source IN ('LABOUR_LAW','CONTRACT','COMPANY_POLICY'))
);

-- One weekly schedule per store and version (draft, then published).  [DFD store D5]
CREATE TABLE SCHEDULE (
  schedule_id INTEGER PRIMARY KEY,
  store_id INTEGER NOT NULL,
  week_start_date DATE NOT NULL,
  version_no SMALLINT NOT NULL,
  status VARCHAR(10) NOT NULL,
  solver_status VARCHAR(10),
  solver_runtime_sec DECIMAL(7,2),
  objective_value DECIMAL(12,2),
  generated_at TIMESTAMP,
  published_by INTEGER,
  published_at TIMESTAMP,
  FOREIGN KEY (store_id) REFERENCES STORE(store_id),
  FOREIGN KEY (published_by) REFERENCES EMPLOYEE(employee_id),
  CHECK (status IN ('DRAFT','PUBLISHED','ARCHIVED')),
  UNIQUE (store_id, week_start_date, version_no)
);

-- An employee assigned to a shift and role on a date.  [DFD store D5]
CREATE TABLE SHIFT_ASSIGNMENT (
  assignment_id INTEGER PRIMARY KEY,
  schedule_id INTEGER NOT NULL,
  employee_id INTEGER NOT NULL,
  shift_def_id INTEGER NOT NULL,
  role_id INTEGER NOT NULL,
  shift_date DATE NOT NULL,
  source VARCHAR(7) NOT NULL,
  FOREIGN KEY (schedule_id) REFERENCES SCHEDULE(schedule_id),
  FOREIGN KEY (employee_id) REFERENCES EMPLOYEE(employee_id),
  FOREIGN KEY (shift_def_id) REFERENCES SHIFT_DEFINITION(shift_def_id),
  FOREIGN KEY (role_id) REFERENCES ROLE(role_id),
  CHECK (source IN ('SOLVER','MANUAL')),
  UNIQUE (schedule_id, employee_id, shift_date, shift_def_id)
);

-- Requests to swap or hand over a shift, approved by a manager.  [DFD store D6]
CREATE TABLE SWAP_REQUEST (
  swap_id INTEGER PRIMARY KEY,
  assignment_id INTEGER NOT NULL,
  requester_id INTEGER NOT NULL,
  target_employee_id INTEGER,
  status VARCHAR(10) NOT NULL,
  requested_at TIMESTAMP NOT NULL,
  decided_by INTEGER,
  decided_at TIMESTAMP,
  FOREIGN KEY (assignment_id) REFERENCES SHIFT_ASSIGNMENT(assignment_id),
  FOREIGN KEY (requester_id) REFERENCES EMPLOYEE(employee_id),
  FOREIGN KEY (target_employee_id) REFERENCES EMPLOYEE(employee_id),
  FOREIGN KEY (decided_by) REFERENCES EMPLOYEE(employee_id),
  CHECK (status IN ('PENDING','APPROVED','REJECTED','CANCELLED'))
);

CREATE INDEX idx_availability_emp ON AVAILABILITY(employee_id, day_of_week);
CREATE INDEX idx_timeoff_emp_dates ON TIME_OFF_REQUEST(employee_id, start_date, end_date);
CREATE INDEX idx_assignment_sched ON SHIFT_ASSIGNMENT(schedule_id);
CREATE INDEX idx_assignment_emp_date ON SHIFT_ASSIGNMENT(employee_id, shift_date);
