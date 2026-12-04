import unittest, tempfile, json, hashlib
from pathlib import Path
from document_library import load_index,verified_master,working_copy
class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)/'app';(self.root/'documents').mkdir(parents=True)
        self.data=b'demo blank master';self.source=self.root/'documents'/'demo.pdf';self.source.write_bytes(self.data)
        self.row=dict(name='Demo',file='demo.pdf',bytes=len(self.data),sha256=hashlib.sha256(self.data).hexdigest());self.write([self.row])
    def tearDown(self):self.temp.cleanup()
    def write(self,rows):(self.root/'document_index.json').write_text(json.dumps(rows))
    def test_index(self):self.assertEqual(load_index(self.root),[self.row])
    def test_hash_mismatch(self):
        self.source.write_bytes(b'changed')
        with self.assertRaises(ValueError):load_index(self.root)
    def test_traversal(self):
        with self.assertRaises(ValueError):verified_master(self.root,{**self.row,'file':'../demo.pdf'})
    def test_windows_traversal(self):
        with self.assertRaises(ValueError):verified_master(self.root,{**self.row,'file':'..\\demo.pdf'})
    def test_duplicate(self):
        self.write([self.row,self.row])
        with self.assertRaises(ValueError):load_index(self.root)
    def test_copy(self):
        dest=Path(self.temp.name)/'copy.pdf';working_copy(self.root,self.row,dest);self.assertEqual(dest.read_bytes(),self.data)
    def test_overwrite(self):
        dest=Path(self.temp.name)/'copy.pdf';dest.write_bytes(b'original')
        with self.assertRaises(FileExistsError):working_copy(self.root,self.row,dest)
        self.assertEqual(dest.read_bytes(),b'original')
    def test_packaged_path(self):
        with self.assertRaises(ValueError):working_copy(self.root,self.row,self.root/'other.pdf')
if __name__=='__main__':unittest.main()
