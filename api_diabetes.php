<?php
declare(strict_types=1);

header('Access-Control-Allow-Origin: *');
header('Access-Control-Allow-Methods: GET, OPTIONS');
header('Access-Control-Allow-Headers: Content-Type');

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'OPTIONS') {
    http_response_code(204);
    exit;
}

$configPath = __DIR__ . DIRECTORY_SEPARATOR . 'db_config.json';
$cfg = [
    'db_host' => '127.0.0.1',
    'db_port' => 3306,
    'db_name' => 'suitecrm_db',
    'db_user' => 'root',
    'db_pass' => '',
    'suitecrm_url' => 'http://localhost/SuiteCRM/public',
    'powerbi_embed_url' => '',
];

if (is_file($configPath)) {
    $loaded = json_decode((string)file_get_contents($configPath), true);
    if (is_array($loaded)) {
        $cfg = array_merge($cfg, $loaded);
    }
}

$dbHost = getenv('DB_HOST') ?: (string)$cfg['db_host'];
$dbPort = (int)(getenv('DB_PORT') ?: $cfg['db_port']);
$dbName = getenv('DB_NAME') ?: (string)$cfg['db_name'];
$dbUser = getenv('DB_USER') ?: (string)$cfg['db_user'];
$dbPass = getenv('DB_PASS');
if ($dbPass === false) {
    $dbPass = (string)$cfg['db_pass'];
}

$action = $_GET['action'] ?? '';

function normalize_hl7_flag(string $rawFlag, string $risk): string
{
    $f = strtoupper(trim($rawFlag));
    if ($f === 'N' || $f === 'H' || $f === 'HH') {
        // Distinguish legacy 'H' when risk is Medium vs High
        if ($f === 'H' && strtolower(trim($risk)) === 'high') {
            return 'HH';
        }
        return $f;
    }
    return match (strtolower(trim($risk))) {
        'low' => 'N',
        'medium' => 'H',
        default => 'HH',
    };
}

function map_class_to_hl7_v2(string $cls): string
{
    return match (strtolower(trim($cls))) {
        'inpatient', 'i' => 'I',
        'emergency', 'e' => 'E',
        default => 'O',
    };
}

function map_class_to_fhir(string $cls): array
{
    return match (strtolower(trim($cls))) {
        'inpatient', 'i' => ['code' => 'IMP', 'display' => 'inpatient encounter'],
        'emergency', 'e' => ['code' => 'EMER', 'display' => 'emergency'],
        default => ['code' => 'AMB', 'display' => 'ambulatory'],
    };
}

function build_fhir_bundle(array $records): array
{
    $entries = [];
    foreach ($records as $r) {
        $mrn = $r['mrn'];
        $visitId = preg_replace('/[^A-Za-z0-9\-]/', '', $mrn . '-' . str_replace('-', '', $r['visit_date']));
        $fhirGender = match (strtoupper($r['gender'])) {
            'M' => 'male',
            'F' => 'female',
            'O' => 'other',
            default => 'unknown',
        };
        $encClass = map_class_to_fhir($r['patient_class']);
        $flag = $r['risk_flag'];
        $interpDisplay = match ($flag) {
            'N' => 'Normal',
            'H' => 'High',
            'HH' => 'Critical high',
            default => 'High',
        };

        $entries[] = [
            'fullUrl' => "urn:uuid:patient-{$mrn}",
            'resource' => [
                'resourceType' => 'Patient',
                'id' => $mrn,
                'identifier' => [
                    ['system' => 'http://kemenkes.go.id/mrn', 'value' => $mrn],
                ],
                'gender' => $fhirGender,
                'birthDate' => $r['dob'],
                'address' => [
                    ['state' => $r['province'], 'country' => 'ID'],
                ],
            ],
        ];
        $entries[] = [
            'fullUrl' => "urn:uuid:encounter-{$visitId}",
            'resource' => [
                'resourceType' => 'Encounter',
                'id' => "enc-{$visitId}",
                'status' => 'finished',
                'class' => [
                    'system' => 'http://terminology.hl7.org/CodeSystem/v3-ActCode',
                    'code' => $encClass['code'],
                    'display' => $encClass['display'],
                ],
                'subject' => ['reference' => "Patient/{$mrn}"],
                'serviceProvider' => ['display' => $r['hospital']],
                'period' => ['start' => $r['visit_date']],
            ],
        ];
        $entries[] = [
            'fullUrl' => "urn:uuid:condition-{$visitId}",
            'resource' => [
                'resourceType' => 'Condition',
                'id' => "cond-{$visitId}",
                'subject' => ['reference' => "Patient/{$mrn}"],
                'encounter' => ['reference' => "Encounter/enc-{$visitId}"],
                'code' => [
                    'coding' => [
                        [
                            'system' => 'http://hl7.org/fhir/sid/icd-10',
                            'code' => $r['icd10'],
                            'display' => $r['diagnosis'],
                        ],
                    ],
                ],
            ],
        ];
        $entries[] = [
            'fullUrl' => "urn:uuid:observation-{$visitId}",
            'resource' => [
                'resourceType' => 'Observation',
                'id' => "obs-{$visitId}",
                'status' => 'final',
                'category' => [
                    [
                        'coding' => [
                            [
                                'system' => 'http://terminology.hl7.org/CodeSystem/observation-category',
                                'code' => 'laboratory',
                                'display' => 'Laboratory',
                            ],
                        ],
                    ],
                ],
                'code' => [
                    'coding' => [
                        [
                            'system' => 'http://loinc.org',
                            'code' => $r['loinc'],
                            'display' => 'Hemoglobin A1c/Hemoglobin.total in Blood',
                        ],
                    ],
                ],
                'subject' => ['reference' => "Patient/{$mrn}"],
                'encounter' => ['reference' => "Encounter/enc-{$visitId}"],
                'effectiveDateTime' => $r['visit_date'],
                'valueQuantity' => [
                    'value' => $r['hba1c'],
                    'unit' => $r['unit'],
                    'system' => 'http://unitsofmeasure.org',
                    'code' => '%',
                ],
                'interpretation' => [
                    [
                        'coding' => [
                            [
                                'system' => 'http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation',
                                'code' => $flag,
                                'display' => $interpDisplay,
                            ],
                        ],
                    ],
                ],
                'referenceRange' => [
                    [
                        'high' => ['value' => 6.5, 'unit' => '%', 'system' => 'http://unitsofmeasure.org', 'code' => '%'],
                        'text' => '<6.5%',
                    ],
                ],
            ],
        ];
        $entries[] = [
            'fullUrl' => "urn:uuid:claim-{$visitId}",
            'resource' => [
                'resourceType' => 'Claim',
                'id' => "clm-{$visitId}",
                'status' => 'active',
                'use' => 'claim',
                'patient' => ['reference' => "Patient/{$mrn}"],
                'created' => $r['visit_date'],
                'provider' => ['display' => $r['hospital']],
                'total' => [
                    'value' => $r['cost'],
                    'currency' => 'IDR',
                ],
            ],
        ];
    }

    return [
        'resourceType' => 'Bundle',
        'type' => 'collection',
        'timestamp' => gmdate('c'),
        'total' => count($entries),
        'entry' => $entries,
    ];
}

function build_hl7_v2_messages(array $records): string
{
    $messages = [];
    $tsNow = gmdate('YmdHis');
    foreach ($records as $idx => $r) {
        $seq = $idx + 1;
        $dob = str_replace('-', '', $r['dob']);
        $vdate = str_replace('-', '', $r['visit_date']);
        $pvClass = map_class_to_hl7_v2($r['patient_class']);
        $flag = $r['risk_flag'];
        $loinc = $r['loinc'];
        $val = number_format($r['hba1c'], 1, '.', '');
        $unit = $r['unit'];
        $cost = (int)$r['cost'];
        $lines = [
            "MSH|^~\\&|SUITECRM_PRM|KEMENKES|BI_ANALYTICS|MOH|{$tsNow}||ORU^R01^ORU_R01|MSG{$seq}|P|2.5.1",
            "PID|1||{$r['mrn']}^^^KEMENKES^MR||^||{$dob}|{$r['gender']}|||^^^^{$r['province']}",
            "PV1|1|{$pvClass}|{$r['hospital']}|||||||||||||||||||||||||||||||||||||||||{$vdate}",
            "DG1|1|I10|{$r['icd10']}^{$r['diagnosis']}^I10|||F",
            "OBX|1|NM|{$loinc}^Hemoglobin A1c/Hemoglobin.total in Blood^LN||{$val}|{$unit}^^^UCUM|<6.5|{$flag}|||F",
            "FT1|1|||{$vdate}||CG|||||{$cost}^IDR",
        ];
        $messages[] = implode("\r\n", $lines);
    }
    return implode("\r\n\r\n", $messages) . "\r\n";
}

try {
    $dsn = sprintf('mysql:host=%s;port=%d;dbname=%s;charset=utf8mb4', $dbHost, $dbPort, $dbName);
    $pdo = new PDO($dsn, $dbUser, $dbPass, [
        PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        PDO::ATTR_TIMEOUT => 5,
    ]);

    if ($action === 'export_csv') {
        $stmt = $pdo->query('SELECT * FROM vw_hl7_kemenkes_diabetes ORDER BY PV1_44_Visit_Date ASC');
        header('Content-Type: text/csv; charset=utf-8');
        header('Content-Disposition: attachment; filename="hl7_diabetes_bi_live.csv"');
        $out = fopen('php://output', 'w');
        $headerWritten = false;
        while ($row = $stmt->fetch()) {
            if (!$headerWritten) {
                fputcsv($out, array_keys($row), ',', '"', '\\');
                $headerWritten = true;
            }
            fputcsv($out, array_values($row), ',', '"', '\\');
        }
        fclose($out);
        exit;
    }

    $stmt = $pdo->query('SELECT * FROM vw_hl7_kemenkes_diabetes ORDER BY PV1_44_Visit_Date ASC');
    $records = [];
    while ($row = $stmt->fetch()) {
        $visitDate = (string)$row['PV1_44_Visit_Date'];
        $risk = (string)$row['Risk_Stratification'];
        $normFlag = normalize_hl7_flag((string)$row['OBX_8_Risk_Flag'], $risk);
        $records[] = [
            'mrn' => (string)$row['PID_3_MRN'],
            'dob' => (string)$row['PID_7_DOB'],
            'age' => (int)$row['Age_Years'],
            'gender' => (string)$row['PID_8_Gender'],
            'province' => (string)$row['PID_11_Province'],
            'patient_class' => (string)$row['PV1_2_Patient_Class'],
            'hospital' => (string)$row['PV1_3_Hospital'],
            'visit_date' => $visitDate,
            'month' => substr($visitDate, 0, 7),
            'year' => substr($visitDate, 0, 4),
            'icd10' => (string)$row['DG1_3_ICD10_Code'],
            'diagnosis' => (string)$row['DG1_4_Diagnosis_Desc'],
            'loinc' => (string)$row['OBX_3_LOINC_Code'],
            'hba1c' => (float)$row['OBX_5_HbA1c_Value'],
            'unit' => (string)$row['OBX_6_Unit'],
            'risk_flag' => $normFlag,
            'obx_8_abnormal_flag' => $normFlag,
            'risk' => $risk,
            'cost' => (int)$row['FT1_11_Care_Cost_IDR'],
        ];
    }

    if ($action === 'fhir') {
        $bundle = build_fhir_bundle($records);
        header('Content-Type: application/fhir+json; charset=utf-8');
        header('Content-Disposition: inline; filename="hl7_fhir_r4_diabetes_bundle.json"');
        echo json_encode($bundle, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_PRETTY_PRINT);
        exit;
    }

    if ($action === 'hl7v2') {
        header('Content-Type: text/plain; charset=utf-8');
        header('Content-Disposition: inline; filename="hl7_v251_oru_r01_diabetes.hl7"');
        echo build_hl7_v2_messages($records);
        exit;
    }

    $contactsActive = null;
    $lastContactSync = null;
    try {
        $cRow = $pdo->query('SELECT COUNT(*) AS cnt, MAX(date_modified) AS last_mod FROM contacts WHERE deleted = 0')->fetch();
        $contactsActive = isset($cRow['cnt']) ? (int)$cRow['cnt'] : null;
        $lastContactSync = $cRow['last_mod'] ?? null;
    } catch (Throwable $ignored) {
    }

    $accountsActive = null;
    try {
        $aRow = $pdo->query('SELECT COUNT(*) AS cnt FROM accounts WHERE deleted = 0')->fetch();
        $accountsActive = isset($aRow['cnt']) ? (int)$aRow['cnt'] : null;
    } catch (Throwable $ignored) {
    }

    $hl7Patients = null;
    try {
        $hRow = $pdo->query('SELECT COUNT(*) AS cnt FROM hl7_pid_patients')->fetch();
        $hl7Patients = isset($hRow['cnt']) ? (int)$hRow['cnt'] : null;
    } catch (Throwable $ignored) {
    }

    header('Content-Type: application/json; charset=utf-8');
    echo json_encode([
        'status' => 'ok',
        'hl7_standard' => 'HL7 v2.5.1 + HL7 FHIR R4',
        'source' => sprintf('MySQL Live (%s.vw_hl7_kemenkes_diabetes)', $dbName),
        'fetched_at' => gmdate('c'),
        'suitecrm' => [
            'database' => $dbName,
            'host' => $dbHost,
            'port' => $dbPort,
            'contacts_active' => $contactsActive,
            'accounts_active' => $accountsActive,
            'hl7_patients' => $hl7Patients,
            'last_contact_sync' => $lastContactSync,
            'url' => (string)$cfg['suitecrm_url'],
        ],
        'powerbi_embed_url' => (string)$cfg['powerbi_embed_url'],
        'records' => $records,
    ], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
} catch (Throwable $e) {
    http_response_code(500);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode([
        'status' => 'error',
        'message' => 'Gagal terhubung ke MySQL suitecrm_db: ' . $e->getMessage(),
        'database' => $dbName,
        'host' => $dbHost,
        'port' => $dbPort,
    ], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
}
