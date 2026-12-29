"""UrbanCart daily sales pipeline (Week 3)."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pendulum
from airflow.exceptions import AirflowFailException
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.providers.standard.sensors.python import PythonSensor
from airflow.sdk import DAG, Variable, task

TZ_NAME = "Asia/Tashkent"


def _business_date_from_context(context: dict) -> dt.date:
    logical_date = context["logical_date"]
    local_dt = pendulum.instance(logical_date).in_timezone(TZ_NAME)
    return local_dt.date() - dt.timedelta(days=1)


def _check_sales_ready(**context) -> bool:
    from urbancart import files

    landing_dir = Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")
    min_share = float(Variable.get("urbancart_min_store_share", default="0.8"))
    business_date = _business_date_from_context(context)
    return files.sales_ready(landing_dir, business_date, min_share)


default_args = {
    "owner": "data-team",
    "retries": 2,
    "retry_delay": dt.timedelta(minutes=5),
}

with DAG(
    dag_id="urbancart_daily",
    schedule="0 6 * * *",
    start_date=pendulum.datetime(2026, 12, 2, tz=TZ_NAME),
    end_date=pendulum.datetime(2026, 12, 15, 6, tz=TZ_NAME),
    catchup=True,
    max_active_runs=1,
    default_args=default_args,
    tags=["urbancart"],
) as dag:
    wait_for_sales = PythonSensor(
        task_id="wait_for_sales",
        python_callable=_check_sales_ready,
        mode="reschedule",
        poke_interval=dt.timedelta(minutes=10),
        timeout=dt.timedelta(hours=3),
    )

    @task
    def create_tables() -> None:
        from urbancart import warehouse

        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        try:
            warehouse.create_tables(conn)
        finally:
            conn.close()

    @task
    def load_sales(**context) -> dict:
        from urbancart import files, transform, warehouse

        landing_dir = Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")
        business_date = _business_date_from_context(context)
        expected = set(files.expected_stores(landing_dir, business_date))
        found = files.list_sales_files(landing_dir, business_date)
        catalog = transform.load_catalog(landing_dir)

        batches = {
            sid: transform.read_sales_file(path, business_date, catalog)
            for sid, path in found.items()
            if sid in expected
        }

        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        try:
            warehouse.load_sales(conn, business_date, batches)
        finally:
            conn.close()

        return {
            "business_date": business_date.isoformat(),
            "stores": len(batches),
            "rows_loaded": sum(len(b.rows) for b in batches.values()),
        }

    @task(retries=0)
    def check_quality(**context) -> list[str]:
        from urbancart import warehouse

        max_reject_rate = float(Variable.get("urbancart_max_reject_rate", default="0.05"))
        business_date = _business_date_from_context(context)

        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        try:
            problems = warehouse.check_quality(conn, business_date, max_reject_rate)
        finally:
            conn.close()

        if problems:
            raise AirflowFailException(f"Quality gate failed for {business_date}: {problems}")
        return problems

    @task
    def build_daily_summary(**context) -> None:
        from urbancart import warehouse

        business_date = _business_date_from_context(context)
        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        try:
            warehouse.build_daily_summary(conn, business_date)
        finally:
            conn.close()

    @task
    def write_report(**context) -> str:
        from urbancart import files, report

        landing_dir = Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")
        reports_dir = Path(Variable.get("urbancart_reports_dir", default="/opt/airflow/reports"))
        business_date = _business_date_from_context(context)
        expected = files.expected_stores(landing_dir, business_date)
        found = files.list_sales_files(landing_dir, business_date)

        hook = PostgresHook(postgres_conn_id="urbancart_dw")
        conn = hook.get_conn()
        try:
            payload = report.build_report(conn, business_date, expected, found)
        finally:
            conn.close()

        reports_dir.mkdir(parents=True, exist_ok=True)
        out_path = reports_dir / f"{business_date.isoformat()}.json"
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return str(out_path)

    t_create = create_tables()
    t_load = load_sales()
    t_quality = check_quality()
    t_summary = build_daily_summary()
    t_report = write_report()

    [wait_for_sales, t_create] >> t_load >> t_quality >> t_summary >> t_report

