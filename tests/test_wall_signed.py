"""kiosk/pi/signed.sh: the wall screen takes only code GitHub signed. Made-up keys stand in for GitHub's."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PI = Path(__file__).resolve().parent.parent / "kiosk/pi"
GITHUB = "968479A1AFF927E37D1A566BB5690EEEBB952194"


def run(*args, env=None, ok=True):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=60, env=env)
    if ok and r.returncode:
        raise AssertionError(f"{args}: {r.stderr}")
    return r


@unittest.skipUnless(shutil.which("gpg") and shutil.which("gpgv"), "needs gpg and gpgv")
class Signed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        t = Path(cls.tmp.name)
        cls.repo, cls.home, cls.bin = t / "repo", t / "gnupg", t / "bin"
        cls.home.mkdir(mode=0o700)
        cls.bin.mkdir()
        cls.accepted = t / "accepted"
        cls.env = {**os.environ, "GNUPGHOME": str(cls.home), "WALL_ACCEPTED": str(cls.accepted),
                   "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
        for who in ("trusted", "stranger"):
            run("gpg", "--batch", "--passphrase", "", "--quick-gen-key", f"{who} <{who}@example.com>", "ed25519", "sign", "0",
                env=cls.env)
        shutil.copy(PI / "signed.sh", cls.bin)
        run("gpg", "--output", cls.bin / "github-web-flow.gpg", "--export", "trusted@example.com", env=cls.env)
        if shutil.which("ssh-keygen"):
            run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", t / "ssh")
        cls.git("init", "-q", "-b", "main", cls.repo, at=t)
        cls.first = cls.commit("trusted")

    @classmethod
    def tearDownClass(cls):
        run("gpgconf", "--kill", "all", env=cls.env, ok=False)
        cls.tmp.cleanup()

    @classmethod
    def git(cls, *args, at=None):
        return run("git", "-C", at or cls.repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *args,
                   env=cls.env).stdout.strip()

    @classmethod
    def commit(cls, signer=None):
        how = {None: ["commit", "--no-gpg-sign"],
               "ssh": ["-c", "gpg.format=ssh", "-c", f"user.signingkey={cls.tmp.name}/ssh.pub", "commit", "-S"]}
        cls.git(*how.get(signer, ["commit", f"-S{signer}@example.com"]), "-q", "--allow-empty", "-m", str(signer))
        return cls.git("rev-parse", "HEAD")

    def setUp(self):
        self.git("reset", "-q", "--hard", self.first)
        self.accepted.unlink(missing_ok=True)

    def ask(self, new, old=None):
        r = run(self.bin / "signed.sh", self.repo, old or self.first, new, env=self.env, ok=False)
        return r.returncode, r.stdout.strip()

    def test_signed_commits_pass(self):
        self.commit("trusted")
        self.assertEqual(self.ask(self.commit("trusted")), (0, ""))

    def test_others_are_refused(self):
        for signer in (None, "stranger", *(["ssh"] if shutil.which("ssh-keygen") else [])):
            with self.subTest(signer=signer):
                new = self.commit(signer)
                self.assertEqual(self.ask(new), (1, f"{new[:7]} isn't signed by GitHub"))
                self.setUp()

    def test_an_unsigned_commit_can_not_hide_under_a_signed_one(self):
        hidden = self.commit()
        self.assertEqual(self.ask(self.commit("trusted")), (1, f"{hidden[:7]} isn't signed by GitHub"))

    def test_a_rewritten_main_is_refused(self):
        newer = self.commit("trusted")
        code, why = self.ask(self.first, old=newer)
        self.assertEqual(code, 1)
        self.assertIn("main was rewritten", why)

    def test_a_person_can_accept_one(self):
        new = self.commit()
        self.accepted.write_text(new + "\n")
        self.assertEqual(self.ask(new), (0, ""))
        self.assertEqual(self.ask(self.commit())[0], 1)

    def test_the_key_in_the_repo_is_githubs(self):
        out = run("gpg", "--show-keys", "--with-colons", PI / "github-web-flow.gpg", env=self.env).stdout
        self.assertEqual(re.findall(r"^fpr:+(\w+):", out, re.M), [GITHUB])


class Nightly(unittest.TestCase):
    def test_checked_before_anything_is_taken(self):
        text = (PI / "nightly.sh").read_text()
        self.assertLess(text.index("/usr/local/lib/wall-kiosk/signed.sh"), text.index("reset --quiet --hard"))


if __name__ == "__main__":
    unittest.main()
