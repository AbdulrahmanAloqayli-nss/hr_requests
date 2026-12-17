# HR Requests

HR Requests is a Frappe app for **Overtime Requests** and **Work From Home Requests** in ERPNext / HRMS.
Each request is approved by the employee's manager, or by HR when there is no manager.

It is a standalone app: it needs HRMS and nothing else. The approval flow is the same as the Attendance
Request approval in [ZK Push](https://github.com/t1nk333r/zk_push), but HR Requests does not need that
app.

Written for Frappe 15, ERPNext 15 and HRMS 15.

## Contents

- [The approval workflow](#the-approval-workflow)
- [Overtime Request](#overtime-request)
- [Work From Home Request](#work-from-home-request)
- [Settings](#settings)
- [Overtime Summary report](#overtime-summary-report)
- [Work From Home Balance report](#work-from-home-balance-report)
- [Install](#install)
- [Update](#update)
- [Uninstall](#uninstall)
- [Development](#development)

## The approval workflow

Both requests go through the same steps:

```
Draft --Send for Approval--> Pending Manager --Approve--> Approved (submitted)
                    \                      \--Reject---> Rejected (closed)
                     \--(no manager)--> Pending HR --Approve / Reject-->
```

- **Draft.** The employee writes the request. **Approver** is filled in from the employee's
  **Reports To** on every save. The approver can't be typed in.
- **Send for Approval** moves the request to **Pending Manager**. The manager gets an in-app
  notification, and the request is shared with them, so a manager needs no HR role.
- The request goes to **Pending HR** instead in two cases. The employee has no Reports To with a user,
  or the manager leaves the request longer than **Escalate After Days**. HR is everyone with HR Manager
  or HR User, and they get a notification.
- The manager approves or rejects with the buttons on the form, through their own Employee role. HR
  (HR Manager, HR User, System Manager) can decide a request in either Pending state. Nobody can approve
  or reject their own request, but a manager or HR can decide a request they filed for someone else.
- After Send for Approval, only HR can change what the manager is approving. That is the employee, the
  dates or times and the reason. The server checks this, so a REST or mobile save is checked too.
- A **rejected** request is closed (docstatus 2, like a cancelled one). The employee can then send a new
  request for the same days.
- A **cancelled** request (HR cancels an approved one) shows **Cancelled**.
- The employee gets a notification when the request is approved, rejected or cancelled.

All notifications are in-app (the bell) and never emailed.

The workflows are named **Overtime Request Approval** and **Work From Home Request Approval**. They are
made on install. After that the app leaves them alone, so changes HR makes in **Workflow** stay. An
update can still add what a new version needs, such as the Cancelled state; it says so in its patch.

## Overtime Request

Fields: **Employee**, **Overtime Date**, **From Time**, **To Time** and **Reason**.

- **Hours** is worked out from the two times. If To Time is at or before From Time, the overtime ends
  the next day (22:00 to 02:00 is 4 hours).
- **Day Type** is **Holiday** when the date is a holiday in the employee's Holiday List, and **Working
  Day** otherwise.
- On a working day the overtime must be **outside the shift**. The shift comes from the day's
  Attendance, or the employee's Shift Assignment or Default Shift. A night shift that started the day
  before is also checked.
- The employee can't ask for overtime that overlaps another open or approved request of theirs.
- The **Attendance on the Day** section shows the approver the shift, the Attendance status and the
  check in / check out of that day. It is refreshed on every save until the request is approved.
- Approving a request only records it. It does not change Attendance or salary. Use the [Overtime
  Summary](#overtime-summary-report) for payroll.

## Work From Home Request

Fields: **Employee**, **From Date**, **To Date** and **Reason**.

- **Working Days** counts the days that are neither holidays nor approved leave. A request with no
  working days is refused.
- The employee can't ask for days that overlap another open or approved Work From Home Request of
  theirs.
- The employee's **Work From Home allowance** (if set) limits each calendar month. The count includes
  requests that are approved or still waiting. The allowance is **Max Days per Month** in the
  [settings](#settings), or the employee's own number (see below).
- The form shows the employee's days in the month of From Date: approved / allowed, how many are
  waiting for a decision, and the last day they worked from home. The employee, their manager and HR see it.

**On approval, Attendance is marked Work From Home** for each working day up to today:

| That day's Attendance | What happens |
| --- | --- |
| None | New Attendance, status Work From Home, with the employee's shift if they have only one |
| Absent (e.g. auto attendance found no punches) | Changed to Work From Home; the old status is kept |
| Present, On Leave, Half Day | Left as it is (they came in, or were on leave) |

HRMS refuses Attendance for a future date. The days still to come are marked when they arrive, by an
hourly job. A day is marked early in the morning, so auto attendance then leaves it alone. Every marked
Attendance links back to the request in **Work From Home Request**.

**Cancelling** an approved request undoes this. The Attendance it made is cancelled, and the Absent days
it changed go back to Absent.

## Settings

**HR Requests Settings** (HR Manager, System Manager):

| Setting | Default | Meaning |
| --- | --- | --- |
| Max Hours per Request | 8 | The most hours one Overtime Request can ask for. 0: no limit. |
| Enable Work From Home Balance | On | Turns on employees' own allowances, the [Work From Home Balance report](#work-from-home-balance-report) and the balance on the request form. Off: none of these, and Max Days per Month applies to everyone. |
| Max Days per Month | 0 | The most Work From Home working days in a calendar month. 0: no limit. |
| Days Back Allowed | 30 | How far back an employee can ask for days. HR can ask for any day. 0: no limit. |
| Escalate After Days | 3 | After this many days in Pending Manager, a request goes to Pending HR. 0: never. |

**An employee's own Work From Home allowance** (when Enable Work From Home Balance is on). On the Employee form (Attendance & Leaves tab, under
Holiday List), tick **Own Work From Home Allowance** and set **Work From Home Days per Month**. That
employee then has their own number instead of Max Days per Month (0: no limit for them). The app adds
these two fields on install.

## Overtime Summary report

The report shows overtime hours per employee for a date range (this month by default), split into
**Working Day Hours** and **Holiday Hours**, with a total. By default it shows approved requests only.
Set **Status** to **Pending** to see what is still waiting, or **All**. It shows only the requests the
user can read, so User Permissions apply.

## Work From Home Balance report

A dashboard for a direct manager. It lists the employees who report to them (**Reports To** on
Employee) with their Work From Home days in a calendar month (this month by default):

| Column | Meaning |
| --- | --- |
| Employee Name | |
| WFH Taken / Allowed | Working days of approved requests in the month / the employee's allowance. Green, orange near the limit, red at it. |
| Remaining | Days left this month. Blank when there is no limit. |
| Waiting for Approval | Days of requests sent and not yet decided (unsent drafts are left out). They are not in Taken. |
| Last WFH Date, Last WFH Day | The last approved Work From Home day up to today, and its weekday. |

Only approved requests count as taken. Cancelled and rejected requests never count. Approved days later
in the month count as taken, since they use the allowance.

A manager sees only their own direct reports, and needs no HR role for it. HR (HR Manager, HR User,
System Manager) can pick any **Manager**, Company or Department, or leave Manager empty to see every
active employee. Open it from the **HR Requests** workspace. It is off when **Enable Work From Home
Balance** is unticked in the settings.

## Permissions

| Role | Can |
| --- | --- |
| Employee | Create, read and edit their own requests, and send them for approval. A manager approves or rejects through the share they get, and sees only the requests sent to them, not their team's unsent drafts (the app limits this; HRMS's User Permission on Employee alone would let a manager see their whole team). |
| HR User, HR Manager, System Manager | Everything, including deciding Pending HR requests and changing sent requests. |

## Install

On the bench (the app needs HRMS installed on the site):

```bash
bench get-app https://github.com/AbdulrahmanAloqayli-nss/hr_requests
```

```bash
bench --site <site> install-app hr_requests
```

The install makes the two workflows, two read-only fields on Attendance (**Work From Home Request**,
and a hidden **Status Before Work From Home**) and the two allowance fields on Employee. Open the **HR Requests** workspace to start.

## Update

```bash
bench update --apps hr_requests
```

Or pull the app and migrate:

```bash
cd apps/hr_requests && git pull && cd ../.. && bench --site <site> migrate
```

## Uninstall

```bash
bench --site <site> uninstall-app hr_requests
```

Uninstalling removes the workflows and the Attendance and Employee fields. Attendance already marked Work From Home
stays.

## Development

GitHub Actions (`.github/workflows/tests.yml`) runs both kinds of test on every push and pull
request. The Frappe tests run on a fresh Frappe 15 site with ERPNext and HRMS.

Unit tests that need no bench:

```bash
python -m unittest -v hr_requests.tests.test_overtime
```

The Frappe tests need a test site with ERPNext and HRMS. They make their own records (`_Test Company`
and so on), so use a site for testing only:

```bash
bench --site <site> set-config allow_tests true
bench --site <site> run-tests --app hr_requests
```

Arabic translations are in `hr_requests/translations/ar.csv`.

## License

MIT
