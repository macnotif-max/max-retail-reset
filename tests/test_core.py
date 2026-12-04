import hashlib
import io
import tarfile
import xml.etree.ElementTree as ET
import zipfile

import pytest
from Crypto.Cipher import AES

from maxreset import device, journal, package
from maxreset.fus import crypto
from maxreset.fus import firmware as fw
from maxreset.fus.client import FusError, normalize_version


# ── Crypto FUS ──────────────────────────────────────────────────────────


def test_nonce_roundtrip():
    nonce = "AbCdEfGhIjKlMnOp"
    assert crypto.decrypt_nonce(crypto.encrypt_nonce(nonce)) == nonce


def test_derive_key_shape():
    k = crypto.derive_key("0123456789abcdef")
    assert len(k) == 32 and k.endswith(crypto.KEY_2)


def test_logic_check():
    value = "ABCDEFGHIJKLMNOP"
    # ord('0') & 0xF == 0 → 'A' ; ord('1') & 0xF == 1 → 'B'
    assert crypto.logic_check(value, "01") == "AB"
    with pytest.raises(ValueError):
        crypto.logic_check("court", "01")


@pytest.mark.parametrize("size", [0, 15, 16, 4095, 4096, 10_000])
def test_decrypt_file_roundtrip(size):
    key = hashlib.md5(b"cle").digest()
    plain = bytes(range(256)) * (size // 256 + 1)
    plain = plain[:size]
    enc = AES.new(key, AES.MODE_ECB).encrypt(crypto.pkcs7_pad(plain))
    out = io.BytesIO()
    seen = []
    crypto.decrypt_file(io.BytesIO(enc), out, key, len(enc), seen.append, chunk_size=4096)
    assert out.getvalue() == plain
    assert sum(seen) == len(enc)


def test_decrypt_wrong_key_detected():
    key = hashlib.md5(b"bonne").digest()
    enc = AES.new(key, AES.MODE_ECB).encrypt(crypto.pkcs7_pad(b"x" * 100))
    with pytest.raises(ValueError):
        crypto.decrypt_file(io.BytesIO(enc), io.BytesIO(), hashlib.md5(b"mauvaise").digest(), len(enc))


# ── Versions / requêtes ─────────────────────────────────────────────────


def test_normalize_version():
    assert normalize_version("A/B/C") == "A/B/C/A"
    assert normalize_version("A/B//D") == "A/B/A/D"
    with pytest.raises(FusError):
        normalize_version("A/B")


def test_inform_request_contains_serial():
    xml = fw.build_inform_request("X230XXU1AYB2/X230OXM1AYB2/X230XXU1AYB2/X230XXU1AYB2", "SM-X230", "XEF", "R9ABC123456", "0123456789abcdef")
    root = ET.fromstring(xml)
    assert root.find("./FUSBody/Put/DEVICE_IMEI_PUSH/Data").text == "R9ABC123456"
    assert root.find("./FUSBody/Put/DEVICE_MODEL_NAME/Data").text == "SM-X230"


def _inform_xml(status="200", filename="SM-X230_2_20250101_abc_fac.zip.enc4"):
    return f"""<FUSMsg><FUSBody>
      <Results><Status>{status}</Status><LATEST_FW_VERSION><Data>X230XXU1AYB2/X230OXM1AYB2/X230XXU1AYB2/X230XXU1AYB2</Data></LATEST_FW_VERSION></Results>
      <Put><BINARY_NAME><Data>{filename}</Data></BINARY_NAME><MODEL_PATH><Data>/neofus/9/</Data></MODEL_PATH>
      <BINARY_BYTE_SIZE><Data>123456</Data></BINARY_BYTE_SIZE><BINARY_CRC><Data>42</Data></BINARY_CRC>
      <LOGIC_VALUE_FACTORY><Data>abcdefghijklmnopqrstuvwx</Data></LOGIC_VALUE_FACTORY></Put>
    </FUSBody></FUSMsg>"""


def test_parse_inform_ok():
    info = fw.parse_inform_response(_inform_xml(), "SM-X230", "XEF", "V/V/V/V")
    assert info.size == 123456 and info.crc32 == 42 and len(info.key) == 16
    assert info.decrypted_name == "SM-X230_2_20250101_abc_fac.zip"
    assert info.ap_version == "V"


def test_parse_inform_needs_serial_message():
    with pytest.raises(FusError, match="numéro de série"):
        fw.parse_inform_response(_inform_xml(status="408"), "SM-X230", "XEF", "V/V/V/V")


# ── Saisies ─────────────────────────────────────────────────────────────


def test_model_validation():
    assert device.normalize_model(" x230 ") == "SM-X230"
    assert device.normalize_model("sm-x520") == "SM-X520"
    assert device.model_problem("SM-X230") is None
    assert device.model_problem("SM-X230N") is None
    assert device.model_problem("Redmi Pad") is not None


def test_serial_validation():
    assert device.normalize_serial("r9 abc-12345 6") == "R9ABC123456"
    assert device.serial_problem("R9ABC123456") is None
    assert device.serial_problem("12") is not None


def test_parse_devinfo():
    info = device.parse_devinfo("junk@#BEGIN_DEVINFO#@MODEL=SM-X230;FWVER=X230XXU1AYA1;SALES=XEF;UN=R9ABC123456;@#END_DEVINFO#@")
    assert info.model == "SM-X230" and info.firmware == "X230XXU1AYA1" and info.sales_code == "XEF"
    assert info.serial == "R9ABC123456"


# ── Paquet firmware ─────────────────────────────────────────────────────


def _make_tar_md5(path, good=True):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        data = b"contenu" * 100
        ti = tarfile.TarInfo("boot.img")
        ti.size = len(data)
        t.addfile(ti, io.BytesIO(data))
    raw = buf.getvalue()
    digest = hashlib.md5(raw).hexdigest() if good else "0" * 32
    path.write_bytes(raw + f"{digest}  {path.name[:-4]}\n".encode())
    return path


def test_verify_tar_md5(tmp_path):
    package.verify_tar_md5(_make_tar_md5(tmp_path / "AP_X230XXU1AYB2.tar.md5"))
    with pytest.raises(package.PackageError):
        package.verify_tar_md5(_make_tar_md5(tmp_path / "BL_X230XXU1AYB2.tar.md5", good=False))


def _names(tmp_path, names):
    return [_make_tar_md5(tmp_path / n) for n in names]


def test_select_files_excludes_home_csc_and_cp_optional(tmp_path):
    files = _names(tmp_path, ["BL_X230A.tar.md5", "AP_X230A.tar.md5", "CSC_OXM_X230A.tar.md5", "HOME_CSC_OXM_X230A.tar.md5"])
    sel = package.select_files(files)
    assert sel.csc.name.startswith("CSC_") and sel.cp is None
    assert [l for l, _ in sel.as_list()] == ["BL", "AP", "CSC"]


def test_select_files_missing_csc(tmp_path):
    files = _names(tmp_path, ["BL_X230A.tar.md5", "AP_X230A.tar.md5", "HOME_CSC_OXM_X230A.tar.md5"])
    with pytest.raises(package.PackageError):
        package.select_files(files)


def test_model_mismatch_refused(tmp_path):
    files = package.select_files(_names(tmp_path, ["BL_X130A.tar.md5", "AP_X130A.tar.md5", "CSC_OXM_X130A.tar.md5"]))
    with pytest.raises(package.PackageError):
        package.check_matches_model(files, "SM-X230", "SM-X230_fw.zip")
    with pytest.raises(package.PackageError):
        package.check_matches_model(files, "SM-X130", "SM-X230_fw.zip")
    package.check_matches_model(files, "SM-X130", "SM-X130_fw.zip")


def test_binary_revision_and_downgrade():
    assert package.binary_revision("X230XXU1AYB2") == 1
    assert package.binary_revision("X520XXS3BXK1/X520OXM3BXK1") == 3
    assert package.binary_revision("X520XXUABXK1") == 10
    package.check_no_downgrade("X230XXU1AYA1", "X230XXU2AYB2/x/x/x")
    package.check_no_downgrade(None, "X230XXU1AYB2")
    with pytest.raises(package.PackageError):
        package.check_no_downgrade("X230XXU3AYA1", "X230XXU2AYB2")


def test_extract_flattens_paths(tmp_path):
    z = tmp_path / "fw.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../../evil/AP_X230.tar.md5", b"data")
        zf.writestr("BL_X230.tar.md5", b"data2")
    out = package.extract(z, tmp_path / "out")
    assert sorted(p.name for p in out) == ["AP_X230.tar.md5", "BL_X230.tar.md5"]
    assert all(p.parent == tmp_path / "out" for p in out)


# ── Journal ─────────────────────────────────────────────────────────────


def test_journal_append(tmp_path):
    p = tmp_path / "j.csv"
    journal.append(journal.Entry(numero_serie="R9", modele="SM-X230", resultat="SUCCES"), p)
    journal.append(journal.Entry(numero_serie="R8", modele="SM-X130"), p)
    lines = p.read_text(encoding="utf-8-sig").splitlines()
    assert lines[0].startswith("date;numero_serie") and len(lines) == 3


# ── Mises à jour ────────────────────────────────────────────────────────


def test_version_compare():
    from maxreset.selfinstall import is_newer

    assert is_newer("v0.1.10", "0.1.9")
    assert not is_newer("v0.1.1", "0.1.1")
    assert not is_newer("v0.1.1", "0.0.0-dev")  # version de développement : jamais de mise à jour
    assert not is_newer("pas-une-version", "0.1.1")


# ── Code administrateur ─────────────────────────────────────────────────


def test_admin_code(tmp_path, monkeypatch):
    from maxreset import admin

    monkeypatch.setenv("MAXRESET_HOME", str(tmp_path))
    assert admin.code_problem("12") and admin.code_problem("1234") and admin.code_problem("0000")
    assert admin.code_problem("abcd") and admin.code_problem("482915") is None
    assert not admin.is_configured()
    admin.save_code("482915")
    assert admin.is_configured()
    assert "482915" not in admin.admin_file().read_text()
    assert admin.check_code("482915") and not admin.check_code("482916")



def test_region_from_name():
    from maxreset.app import region_from_name

    assert region_from_name("SAMFW.COM_SM-X230_XEF_X230XXU1AYJB_fac.zip") == "XEF"
    assert region_from_name("CSC_OXM_X230OXM1AYJB_MQB.tar.md5") == "OXM"
    assert region_from_name("SM-X230_firmware.zip") == ""
