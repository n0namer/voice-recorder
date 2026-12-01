from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class DriveUploadIntegritySourceTests(unittest.TestCase):
    def test_create_and_update_require_drive_size_and_md5_readback(self):
        source = (ROOT / 'app/src/main/java/com/stargrad/voice/drive/DriveUploader.kt').read_text(encoding='utf-8-sig')
        self.assertEqual(2, source.count('size,mimeType,md5Checksum'))
        self.assertEqual(2, source.count('DriveUploadIntegrity.requireMatch(local, it.size, it.md5Checksum)'))

    def test_integrity_check_streams_file_and_fails_closed(self):
        source = (ROOT / 'app/src/main/java/com/stargrad/voice/drive/DriveUploadIntegrity.kt').read_text(encoding='utf-8-sig')
        self.assertIn('MessageDigest.getInstance("MD5")', source)
        self.assertIn('file.inputStream().buffered()', source)
        self.assertIn('remoteSize.toLong() == expectedSize', source)
        self.assertIn('Drive did not return md5Checksum', source)
        self.assertIn('MD5 readback mismatch', source)

if __name__ == '__main__':
    unittest.main()
