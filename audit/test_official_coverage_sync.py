import json
import unittest
from official_coverage_sync import operations, result, url_path, ROOT


def spec(typ="string",desc="desc",deprecated=False):
    return json.dumps({"paths":{"/sample":{"get":{"description":desc,"deprecated":deprecated,
                        "responses":{"200":{"schema":{"$ref":"#/components/schemas/A"}}}}}},
                        "components":{"schemas":{"A":{"properties":{"foo":{"type":typ}}}}}}).encode()


class Drift(unittest.TestCase):
    def test_ref_change(self):
        self.assertNotEqual(operations(spec()),operations(spec(typ="integer")))

    def test_prose_only(self):
        self.assertEqual(operations(spec()),operations(spec(desc="new")))

    def test_deprecation(self):
        self.assertNotEqual(operations(spec()),operations(spec(deprecated=True)))

    def test_boundaries(self):
        for uri in ("http://docs.simmer.markets/x.md","https://api.simmer.markets/x.md",
                    ROOT+"x.md?k=x", ROOT+"a/../x.md","https://docs.simmer.markets@wrong.test/x.md",
                    ROOT+"x"):
            with self.assertRaises(ValueError,msg=uri): url_path(uri)

    def test_failed_download_not_deletion(self):
        old={"openapi":operations(spec()),"indexed_markdown_paths":["a.md"],
             "documentation_sha256":{"a.md":"old","openapi.json":"spec"}}
        diff=result({"openapi.json":spec()},["a.md"],{"a.md":"HTTP_503"},spec(),old)
        self.assertNotIn("a.md",diff["previous_official_drift"]["downloaded_docs"]["removed"])

    def test_unresolved_ref_explicit(self):
        new=spec().replace(b"#/components/schemas/A",b"https://example.invalid/a")
        self.assertEqual(operations(new)["GET /sample"]["contract_status"],"UNRESOLVED_REFERENCE_REVIEW")


if __name__=="__main__":
    unittest.main()
