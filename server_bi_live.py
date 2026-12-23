import csv
import datetime
import io
import json
import mimetypes
import os
import re
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pymysql

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "db_config.json"

DEFAULT_CONFIG = {
    "db_host": "127.0.0.1",
    "db_port": 3306,
    "db_name": "suitecrm_db",
    "db_user": "root",
    "db_pass": "",
    "suitecrm_url": "http://localhost/SuiteCRM/public",
    "powerbi_embed_url": "",
}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.is_file():
        try:
            loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass

    if os.getenv("DB_HOST"):
        cfg["db_host"] = os.getenv("DB_HOST")
    if os.getenv("DB_PORT"):
        cfg["db_port"] = int(os.getenv("DB_PORT"))
    if os.getenv("DB_NAME"):
        cfg["db_name"] = os.getenv("DB_NAME")
    if os.getenv("DB_USER"):
        cfg["db_user"] = os.getenv("DB_USER")
    if os.getenv("DB_PASS") is not None:
        cfg["db_pass"] = os.getenv("DB_PASS")
    return cfg


def get_connection(cfg: dict):
    return pymysql.connect(
        host=str(cfg["db_host"]),
        port=int(cfg["db_port"]),
        user=str(cfg["db_user"]),
        password=str(cfg["db_pass"]),
        database=str(cfg["db_name"]),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
        read_timeout=10,
    )


def normalize_hl7_flag(raw_flag: str, risk: str) -> str:
    f = str(raw_flag).strip().upper()
    rl = str(risk).strip().lower()
    if f in ("N", "H", "HH"):
        if f == "H" and rl == "high":
            return "HH"
        return f
    if rl == "low":
        return "N"
    if rl == "medium":
        return "H"
    return "HH"


def map_class_to_hl7_v2(cls: str) -> str:
    cl = str(cls).strip().lower()
    if cl in ("inpatient", "i"):
        return "I"
    if cl in ("emergency", "e"):
        return "E"
    return "O"


def map_class_to_fhir(cls: str) -> tuple[str, str]:
    cl = str(cls).strip().lower()
    if cl in ("inpatient", "i"):
        return ("IMP", "inpatient encounter")
    if cl in ("emergency", "e"):
        return ("EMER", "emergency")
    return ("AMB", "ambulatory")


def build_fhir_bundle(records: list[dict]) -> dict:
    entries = []
    for r in records:
        mrn = r["mrn"]
        visit_id = re.sub(r"[^A-Za-z0-9\-]", "", f"{mrn}-{r['visit_date'].replace('-', '')}")
        g = str(r["gender"]).upper()
        fhir_gender = "male" if g == "M" else ("female" if g == "F" else ("other" if g == "O" else "unknown"))
        enc_code, enc_display = map_class_to_fhir(r["patient_class"])
        flag = r["risk_flag"]
        interp_display = "Normal" if flag == "N" else ("High" if flag == "H" else "Critical high")

        entries.append(
            {
                "fullUrl": f"urn:uuid:patient-{mrn}",
                "resource": {
                    "resourceType": "Patient",
                    "id": mrn,
                    "identifier": [{"system": "http://kemenkes.go.id/mrn", "value": mrn}],
                    "gender": fhir_gender,
                    "birthDate": r["dob"],
                    "address": [{"state": r["province"], "country": "ID"}],
                },
            }
        )
        entries.append(
            {
                "fullUrl": f"urn:uuid:encounter-{visit_id}",
                "resource": {
                    "resourceType": "Encounter",
                    "id": f"enc-{visit_id}",
                    "status": "finished",
                    "class": {
                        "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
                        "code": enc_code,
                        "display": enc_display,
                    },
                    "subject": {"reference": f"Patient/{mrn}"},
                    "serviceProvider": {"display": r["hospital"]},
                    "period": {"start": r["visit_date"]},
                },
            }
        )
        entries.append(
            {
                "fullUrl": f"urn:uuid:condition-{visit_id}",
                "resource": {
                    "resourceType": "Condition",
                    "id": f"cond-{visit_id}",
                    "subject": {"reference": f"Patient/{mrn}"},
                    "encounter": {"reference": f"Encounter/enc-{visit_id}"},
                    "code": {
                        "coding": [
                            {
                                "system": "http://hl7.org/fhir/sid/icd-10",
                                "code": r["icd10"],
                                "display": r["diagnosis"],
                            }
                        ]
                    },
                },
            }
        )
        entries.append(
            {
                "fullUrl": f"urn:uuid:observation-{visit_id}",
                "resource": {
                    "resourceType": "Observation",
                    "id": f"obs-{visit_id}",
                    "status": "final",
                    "category": [
                        {
                            "coding": [
                                {
                                    "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                                    "code": "laboratory",
                                    "display": "Laboratory",
                                }
                            ]
                        }
                    ],
                    "code": {
                        "coding": [
                            {
                                "system": "http://loinc.org",
                                "code": r["loinc"],
                                "display": "Hemoglobin A1c/Hemoglobin.total in Blood",
                            }
                        ]
                    },
                    "subject": {"reference": f"Patient/{mrn}"},
                    "encounter": {"reference": f"Encounter/enc-{visit_id}"},
                    "effectiveDateTime": r["visit_date"],
                    "valueQuantity": {
                        "value": r["hba1c"],
                        "unit": r["unit"],
                        "system": "http://unitsofmeasure.org",
                        "code": "%",
                    },
                    "interpretation": [
                        {
                            "coding": [
                                {
                                    "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation",
                                    "code": flag,
                                    "display": interp_display,
                                }
                            ]
                        }
                    ],
                    "referenceRange": [
                        {
                            "high": {"value": 6.5, "unit": "%", "system": "http://unitsofmeasure.org", "code": "%"},
                            "text": "<6.5%",
                        }
                    ],
                },
            }
        )
        entries.append(
            {
                "fullUrl": f"urn:uuid:claim-{visit_id}",
                "resource": {
                    "resourceType": "Claim",
                    "id": f"clm-{visit_id}",
                    "status": "active",
                    "use": "claim",
                    "patient": {"reference": f"Patient/{mrn}"},
                    "created": r["visit_date"],
                    "provider": {"display": r["hospital"]},
                    "total": {"value": r["cost"], "currency": "IDR"},
                },
            }
        )

    return {
        "resourceType": "Bundle",
        "type": "collection",
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "total": len(entries),
        "entry": entries,
    }


def build_hl7_v2_messages(records: list[dict]) -> str:
    ts_now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d%H%M%S")
    messages = []
    for idx, r in enumerate(records, start=1):
        dob = r["dob"].replace("-", "")
        vdate = r["visit_date"].replace("-", "")
        pv_class = map_class_to_hl7_v2(r["patient_class"])
        val = f"{r['hba1c']:.1f}"
        lines = [
            f"MSH|^~\\&|SUITECRM_PRM|KEMENKES|BI_ANALYTICS|MOH|{ts_now}||ORU^R01^ORU_R01|MSG{idx}|P|2.5.1",
            f"PID|1||{r['mrn']}^^^KEMENKES^MR||^||{dob}|{r['gender']}|||^^^^{r['province']}",
            f"PV1|1|{pv_class}|{r['hospital']}|||||||||||||||||||||||||||||||||||||||||{vdate}",
            f"DG1|1|I10|{r['icd10']}^{r['diagnosis']}^I10|||F",
            f"OBX|1|NM|{r['loinc']}^Hemoglobin A1c/Hemoglobin.total in Blood^LN||{val}|{r['unit']}^^^UCUM|<6.5|{r['risk_flag']}|||F",
            f"FT1|1|||{vdate}||CG|||||{r['cost']}^IDR",
        ]
        messages.append("\r\n".join(lines))
    return "\r\n\r\n".join(messages) + "\r\n"


def fetch_records(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM vw_hl7_kemenkes_diabetes ORDER BY PV1_44_Visit_Date ASC")
        rows = cur.fetchall()
        records = []
        for row in rows:
            vd = str(row["PV1_44_Visit_Date"])
            risk = str(row["Risk_Stratification"])
            norm_flag = normalize_hl7_flag(str(row["OBX_8_Risk_Flag"]), risk)
            records.append(
                {
                    "mrn": str(row["PID_3_MRN"]),
                    "dob": str(row["PID_7_DOB"]),
                    "age": int(row["Age_Years"]),
                    "gender": str(row["PID_8_Gender"]),
                    "province": str(row["PID_11_Province"]),
                    "patient_class": str(row["PV1_2_Patient_Class"]),
                    "hospital": str(row["PV1_3_Hospital"]),
                    "visit_date": vd,
                    "month": vd[:7],
                    "year": vd[:4],
                    "icd10": str(row["DG1_3_ICD10_Code"]),
                    "diagnosis": str(row["DG1_4_Diagnosis_Desc"]),
                    "loinc": str(row["OBX_3_LOINC_Code"]),
                    "hba1c": float(row["OBX_5_HbA1c_Value"]),
                    "unit": str(row["OBX_6_Unit"]),
                    "risk_flag": norm_flag,
                    "obx_8_abnormal_flag": norm_flag,
                    "risk": risk,
                    "cost": int(row["FT1_11_Care_Cost_IDR"]),
                }
            )
        return records


def fetch_live_payload(cfg: dict) -> dict:
    conn = get_connection(cfg)
    try:
        records = fetch_records(conn)
        contacts_active = None
        last_contact_sync = None
        accounts_active = None
        hl7_patients = None
        with conn.cursor() as cur:
            try:
                cur.execute("SELECT COUNT(*) AS cnt, MAX(date_modified) AS last_mod FROM contacts WHERE deleted = 0")
                crow = cur.fetchone()
                if crow:
                    contacts_active = int(crow["cnt"])
                    lm = crow.get("last_mod")
                    last_contact_sync = lm.isoformat() if hasattr(lm, "isoformat") else (str(lm) if lm else None)
            except Exception:
                pass
            try:
                cur.execute("SELECT COUNT(*) AS cnt FROM accounts WHERE deleted = 0")
                arow = cur.fetchone()
                if arow:
                    accounts_active = int(arow["cnt"])
            except Exception:
                pass
            try:
                cur.execute("SELECT COUNT(*) AS cnt FROM hl7_pid_patients")
                hrow = cur.fetchone()
                if hrow:
                    hl7_patients = int(hrow["cnt"])
            except Exception:
                pass

        return {
            "status": "ok",
            "hl7_standard": "HL7 v2.5.1 + HL7 FHIR R4",
            "source": f"MySQL Live ({cfg['db_name']}.vw_hl7_kemenkes_diabetes)",
            "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "suitecrm": {
                "database": str(cfg["db_name"]),
                "host": str(cfg["db_host"]),
                "port": int(cfg["db_port"]),
                "contacts_active": contacts_active,
                "accounts_active": accounts_active,
                "hl7_patients": hl7_patients,
                "last_contact_sync": last_contact_sync,
                "url": str(cfg.get("suitecrm_url", "")),
            },
            "powerbi_embed_url": str(cfg.get("powerbi_embed_url", "")),
            "records": records,
        }
    finally:
        conn.close()


def fetch_live_csv(cfg: dict) -> bytes:
    conn = get_connection(cfg)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM vw_hl7_kemenkes_diabetes ORDER BY PV1_44_Visit_Date ASC")
            rows = cur.fetchall()
            buf = io.StringIO()
            if rows:
                writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                for row in rows:
                    clean_row = {
                        k: (v.isoformat() if hasattr(v, "isoformat") else v)
                        for k, v in row.items()
                    }
                    writer.writerow(clean_row)
            return buf.getvalue().encode("utf-8")
    finally:
        conn.close()


class BILiveHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        sys.stdout.write(f"[BI-LIVE] {self.address_string()} - {format % args}\n")
        sys.stdout.flush()

    def _send_cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, status_code: int, payload: dict, content_type: str = "application/json; charset=utf-8", indent: int | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=indent).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._send_cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/diabetes":
            cfg = load_config()
            try:
                self._send_json(200, fetch_live_payload(cfg))
            except Exception as e:
                self._send_json(
                    500,
                    {
                        "status": "error",
                        "message": f"Gagal terhubung ke MySQL {cfg['db_name']}: {e}",
                        "database": str(cfg["db_name"]),
                        "host": str(cfg["db_host"]),
                        "port": int(cfg["db_port"]),
                    },
                )
            return

        if path == "/api/fhir":
            cfg = load_config()
            try:
                conn = get_connection(cfg)
                try:
                    records = fetch_records(conn)
                finally:
                    conn.close()
                bundle = build_fhir_bundle(records)
                self._send_json(200, bundle, content_type="application/fhir+json; charset=utf-8", indent=2)
            except Exception as e:
                self._send_json(500, {"status": "error", "message": f"Gagal menghasilkan FHIR R4 Bundle: {e}"})
            return

        if path == "/api/hl7v2":
            cfg = load_config()
            try:
                conn = get_connection(cfg)
                try:
                    records = fetch_records(conn)
                finally:
                    conn.close()
                msg_bytes = build_hl7_v2_messages(records).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Disposition", 'inline; filename="hl7_v251_oru_r01_diabetes.hl7"')
                self.send_header("Content-Length", str(len(msg_bytes)))
                self._send_cors()
                self.end_headers()
                self.wfile.write(msg_bytes)
            except Exception as e:
                self._send_json(500, {"status": "error", "message": f"Gagal menghasilkan HL7 v2.5.1: {e}"})
            return

        if path == "/api/export_csv":
            cfg = load_config()
            try:
                csv_bytes = fetch_live_csv(cfg)
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="hl7_diabetes_bi_live.csv"')
                self.send_header("Content-Length", str(len(csv_bytes)))
                self._send_cors()
                self.end_headers()
                self.wfile.write(csv_bytes)
            except Exception as e:
                self._send_json(500, {"status": "error", "message": f"Gagal export CSV dari MySQL: {e}"})
            return

        rel = "dashboard_diabetes_hl7.html" if path in ("/", "") else path.lstrip("/")
        if rel.endswith(".php") or "db_config.json" in rel:
            self._send_json(403, {"status": "error", "message": "Forbidden"})
            return

        target = (BASE_DIR / rel).resolve()
        try:
            target.relative_to(BASE_DIR)
        except ValueError:
            self._send_json(403, {"status": "error", "message": "Forbidden"})
            return

        if not target.is_file():
            self._send_json(404, {"status": "error", "message": f"Not found: {path}"})
            return

        content = target.read_bytes()
        ctype, _ = mimetypes.guess_type(str(target))
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8" if (ctype or "").startswith("text/") else (ctype or "application/octet-stream"))
        self.send_header("Content-Length", str(len(content)))
        self._send_cors()
        self.end_headers()
        self.wfile.write(content)


def main() -> None:
    port = int(os.getenv("PORT", "8050"))
    server = ThreadingHTTPServer(("127.0.0.1", port), BILiveHandler)
    print(f"Diabetes BI Live Server running at http://127.0.0.1:{port}")
    print("Endpoints: /api/diabetes | /api/fhir (FHIR R4) | /api/hl7v2 (ORU^R01) | /api/export_csv")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.server_close()


if __name__ == "__main__":
    main()
