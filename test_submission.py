"""Submission boundaries and maintenance rollback, using synthetic files only."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import package_submission as package

ROOT=Path(__file__).resolve().parent


class SubmissionTests(unittest.TestCase):
    def test_only_submission_paths_are_allowed(self):
        for name in ('handoff/context.json','.local-run/credentials.json','unknown.json','exports/old.zip','web/.env'):
            self.assertTrue(package.is_excluded(name),name)
        for name in ('web/platform.js','x10web/ssi_v3.py','report/report.md','README.md','.env.example'):
            self.assertFalse(package.is_excluded(name),name)

    def test_scanner_recognizes_ssi_and_private_key_formats_without_echoing_them(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            values=["consumerSecret='"+'A'*32+"'",'SSI_CONSUMER_SECRET='+'D'*32,'<RSAKeyValue><Modulus>'+'B'*60,'PFJTQUtleVZhbHVl'+'C'*100]
            for i,value in enumerate(values):
                path=root/f'{i}.txt';path.write_text(value,encoding='utf-8')
                with patch.object(package,'ROOT',root):
                    findings=package.scan_for_secrets([path])
                self.assertTrue(findings)
                self.assertNotIn(value,' '.join(findings))


@unittest.skipUnless(shutil.which('powershell.exe'),'Windows PowerShell required')
class MaintenanceTests(unittest.TestCase):
    def run_fixture(self,valid,resume=False):
        handoff_root = ROOT / 'handoff'
        handoff_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=handoff_root) as directory:
            root=Path(directory)
            run=root/'.local-run';run.mkdir()
            (run/'ssi-user-encrypted.json').write_text(json.dumps({'provider':'SSI_FASTCONNECT_DATA','consumerId':'synthetic','consumerSecret':'synthetic'}))
            active=root/'analysis_data';active.mkdir()
            (active/'generation.txt').write_text('old')
            script=(ROOT/'run-ssi-pipeline.ps1').read_text(encoding='utf-8')
            script=script.replace('-m x10web.ssi_pipeline','fixture_pipeline.py')
            python_exe=str(Path(sys.executable)).replace("'", "''")
            script=script.replace("$pythonExe = Join-Path $HOME '.venv/Scripts/python.exe'",f"$pythonExe = '{python_exe}'")
            script=script.replace("$plain = [Net.NetworkCredential]::new('', (ConvertTo-SecureString $record.($mapping[0]))).Password","$plain = 'synthetic'")
            (root/'run-ssi-pipeline.ps1').write_text(script,encoding='utf-8-sig')
            (root/'fixture_pipeline.py').write_text("import sys,pathlib\np=pathlib.Path(sys.argv[sys.argv.index('--analysis-dir')+1]);(p/'generation.txt').write_text('new')\n")
            (root/'validate_analysis_data.py').write_text('import sys\nsys.exit('+('0' if valid else '7')+')\n')
            if resume:
                (run/'server.pid').write_text('999999')
                (root/'stop-x10.ps1').write_text("Set-Content -LiteralPath (Join-Path $PSScriptRoot 'stopped.txt') -Value stopped\nexit 0\n")
                (root/'start-x10.ps1').write_text("param([switch]$Live,[switch]$Background,[int]$Port,[int]$WsPort)\n@{live=[bool]$Live;port=$Port;ws=$WsPort}|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $PSScriptRoot 'resumed.json')\nexit 0\n")
            quoted=str(root/'run-ssi-pipeline.ps1').replace("'","''")
            # Stub only OS process enumeration and credential decoding inside this
            # isolated fixture process; no real credentials or server are touched.
            process_fixture="@()"
            if resume:
                script_path=str(root/'web_platform.py').replace("'","''")
                process_fixture="@([pscustomobject]@{Name='python.exe';ProcessId=999999;CommandLine='"+script_path+" --ssi --port 19170 --ws-port 19171'})"
            command="function Get-CimInstance { "+process_fixture+" }; & '"+quoted+"'"
            result=subprocess.run(['powershell.exe','-NoProfile','-Command',command],capture_output=True,timeout=35)
            self.assertEqual(result.returncode==0,valid,result.stderr.decode(errors='replace'))
            self.assertEqual((active/'generation.txt').read_text(),'new' if valid else 'old')
            if resume:
                self.assertTrue((root/'stopped.txt').exists())
                self.assertEqual(json.loads((root/'resumed.json').read_text(encoding='utf-8-sig')),{'live':True,'port':19170,'ws':19171})

    def test_validated_generation_is_published(self):
        self.run_fixture(True)

    def test_failed_validation_preserves_original_generation(self):
        self.run_fixture(False)

    def test_previous_server_mode_and_ports_resume_after_success(self):
        self.run_fixture(True,resume=True)

    def test_previous_server_resumes_old_data_after_failed_validation(self):
        self.run_fixture(False,resume=True)


if __name__=='__main__':unittest.main()
