"""Reference reasons and C# type-position rules, from memory: no files needed."""

from unittest.mock import patch

from crt_ep.application.index import symbols as index_symbols
from crt_ep.application.index.symbols import Symbols, mentioned
from crt_ep.domain.csharp.type_places import declared_type_names, is_type_place
from crt_ep.domain.schema.references import CONFIRMED, REASONS, UNCONFIRMED_EDGE_VIAS, is_confirmed, surest
from crt_ep.shared.text import mask

UID = "5d2a1c3e-0000-4000-8000-000000000001"


def reason(path: str, text: str, exact: str = "UsrBox", key: str | None = None) -> str:
    """Classify one target in one text."""
    k = key or exact.lower()
    return mentioned([(path, text)], Symbols({k: "Target"}, {k: (exact,)}, {}), "UsrSelf")["Target"]


def test_reason_order_and_confirmed():
    assert REASONS == ("uid", "metadata", "type", "literal", "text")
    assert CONFIRMED == frozenset({"uid", "metadata", "type"})
    assert UNCONFIRMED_EDGE_VIAS == frozenset({"string", "uncovered"})
    assert [is_confirmed(r) for r in REASONS] == [True, True, True, False, False]
    for i, a in enumerate(REASONS):
        for j, b in enumerate(REASONS):
            assert surest(a, b) == REASONS[min(i, j)], (a, b)


def test_file_kinds_without_csharp_type():
    assert reason("Schemas/UsrA/metadata.json", '{"Name": "UsrBox"}') == "literal"
    assert reason("Schemas/UsrA/METADATA.JSON", '{"Name": "UsrBox"}') == "literal"
    assert reason("Schemas/UsrA/UsrA.js", 'var x = "UsrBox";') == "literal"
    assert reason("Schemas/UsrA/UsrA.js", "var x = 'UsrBox';") == "literal"
    assert reason("Schemas/UsrA/UsrA.js", "var x = `UsrBox`;") == "literal"
    assert reason("Schemas/UsrA/UsrA.js", "// UsrBox\nvar x = UsrBox;") == "text"
    assert reason("Schemas/UsrA/UsrA.js", 'var x = "UsrBox\';') == "text"
    assert reason("Schemas/UsrA/UsrA.js", 'var a = "x", b = UsrBox, c = "y";') == "text"
    assert reason("Schemas/UsrA/UsrA.js", '// "UsrBox"') == "literal"  # .js is not masked; quoted name in a comment is still uncertain (`literal`)
    with patch.object(index_symbols, "mask", side_effect=AssertionError("js must not call mask")):
        assert reason("Schemas/UsrA/UsrA.js", 'var x = "UsrBox";') == "literal"
        assert reason("Schemas/UsrA/UsrA.js", "var x = UsrBox;") == "text"
    assert reason("SqlScripts/UsrA/UsrA.sql", 'select * from "UsrBox";') == "text"
    assert reason("Schemas/UsrA/UsrA.less", ".UsrBox { color: red; }") == "text"
    assert reason("Schemas/UsrA/UsrA.css", ".UsrBox { color: red; }") == "text"


def test_every_csharp_type_position():
    cases = [
        # after new
        ("new_ctor", "var x = new UsrBox();"),
        ("new_init", "var x = new UsrBox { A = 1 };"),
        ("new_array", "var x = new UsrBox[4];"),
        ("new_qualified", "var x = new Terrasoft.Core.UsrBox();"),
        # typeof, nameof, is, as
        ("typeof", "var t = typeof(UsrBox);"),
        ("typeof_qualified", "var t = typeof(Ns.UsrBox);"),
        ("typeof_array", "var t = typeof(UsrBox[]);"),
        ("nameof", "var n = nameof(UsrBox);"),
        ("is", "if (x is UsrBox) { }"),
        ("is_not", "if (x is not UsrBox) { }"),
        ("is_pattern", "if (x is UsrBox b) { }"),
        ("as", "var b = x as UsrBox;"),
        ("as_qualified", "var b = x as Ns.UsrBox;"),
        # base list and generic constraint
        ("base_class", "public class Child : UsrBox { }"),
        ("base_second", "public class Child : BaseObj, UsrBox { }"),
        ("base_qualified", "public class Child : IOne, Ns.UsrBox { }"),
        ("base_generic_before", "public class Child : Base<int>, UsrBox { }"),
        ("base_record", "public record Child(int Id) : UsrBox;"),
        ("constraint", "public class G<T> where T : class, UsrBox, new() { }"),
        ("constraint_first", "void F<T>() where T : UsrBox { }"),
        # inside <...>
        ("generic_arg", "List<UsrBox> xs;"),
        ("generic_nested", "Dictionary<string, List<Ns.UsrBox>> xs;"),
        ("generic_method", "svc.Get<UsrBox>();"),
        ("generic_nullable", "Task<UsrBox?> t;"),
        ("generic_array", "IEnumerable<UsrBox[]> t;"),
        # attributes in [...]
        ("attr_bare", "[UsrBox]\npublic class C { }"),
        ("attr_args", "[UsrBox(1, \"x\")]\npublic class C { }"),
        ("attr_second", "[Other(1), UsrBox]\npublic class C { }"),
        ("attr_target", "[assembly: UsrBox]\n"),
        ("attr_param", "void F([UsrBox] int x) { }"),
        ("attr_qualified", "[Ns.UsrBox]\npublic class C { }"),
        # before . when starting with capital
        ("static_call", "UsrBox.Create();"),
        ("static_member", "var v = UsrBox.Default;"),
        ("static_case", "switch (x) { case UsrBox.One: break; }"),
        # before another identifier (field, property, parameter, local, method return)
        ("field", "public class C { private UsrBox _box; }"),
        ("property_same_name", "public class C { public UsrBox UsrBox { get; } }"),
        ("param", "void F(UsrBox box) { }"),
        ("param_ref", "void F(ref UsrBox box) { }"),
        ("param_out", "TryGet(out UsrBox box);"),
        ("local", "void F() { UsrBox b = null; }"),
        ("local_nullable", "void F() { UsrBox? b = null; }"),
        ("local_array", "void F() { UsrBox[] b = null; }"),
        ("method_return", "public UsrBox GetBox() { return null; }"),
        ("qualified_var", "void F() { Ns.UsrBox b = null; }"),
        ("catch_param", "try { } catch (UsrBox ex) { }"),
        ("catch_bare", "try { } catch (UsrBox) { }"),
        ("foreach_var", "foreach (UsrBox b in list) { }"),
        # cast
        ("cast_assign", "var a = (UsrBox)x;"),
        ("cast_return", "return (UsrBox)x;"),
        ("cast_paren", "((UsrBox)x).Run();"),
        ("cast_qualified", "var a = (Ns.UsrBox)x;"),
        ("cast_nullable", "var a = (UsrBox?)x;"),
        ("cast_array", "var a = (UsrBox[])x;"),
        ("cast_arg", "Foo((UsrBox)x);"),
        ("cast_null", "var a = (UsrBox)null;"),
        ("cast_expr", "var a = (UsrBox)(x + y);"),
    ]
    for label, code in cases:
        assert reason("Files/cs/A.cs", code) == "type", (label, code)

    # attribute with its full name; bare stem is a known miss when `names` holds only the full name (S3)
    assert reason("Files/cs/A.cs", "[UsrTagAttribute]\nclass C {}", exact="UsrTagAttribute") == "type"
    assert mentioned([("Files/cs/A.cs", "[UsrTag]\nclass C {}")], Symbols({"usrtagattribute": "Files/cs/UsrTagAttribute.cs"}, {"usrtagattribute": ("UsrTagAttribute",)}, {}), "UsrSelf") == {}
    for snippet in ("[UsrTag]\nclass C {}", "[UsrTag(1)]\nclass C {}"):
        masked = mask(snippet)
        at = masked.index("UsrTag")
        assert is_type_place(masked, at, at + len("UsrTag")), snippet
    assert declared_type_names("class UsrB {}\ninterface IUsrA {}\nstruct UsrB {}") == ["IUsrA", "UsrB"]
    assert declared_type_names("// the class that does work\n/* interface Fake */\n[Attr]\npublic sealed record class UsrReal {}\n") == ["UsrReal"]
    assert declared_type_names("// class that\n") == []
    assert declared_type_names("void F<T>() where T :\nclass\nwhere U : struct\n") == []
    assert declared_type_names("public class where {}\n") == []


def test_csharp_traps_are_not_type():
    traps = [
        # property / member access after dot
        ("member_read", "var x = obj.UsrBox;", "text"),
        ("member_chain", "var x = obj.UsrBox.Name;", "text"),
        ("member_null_cond", "var x = obj?.UsrBox;", "text"),
        ("nameof_member", "var n = nameof(obj.UsrBox);", "text"),
        ("enum_in_is", "if (x is OtherEnum.UsrBox) { }", "text"),
        ("using_ns", "using MyCompany.UsrBox;", "text"),
        ("using_ns_head", "using UsrBox.Models;", "text"),
        ("namespace_head", "namespace UsrBox.Models { }", "text"),
        # property named like a type (only when it stands in the member-name slot)
        ("prop_decl_name", "public class C { public string UsrBox { get; set; } }", "text"),
        ("field_decl_name", "public class C { private int UsrBox = 1; }", "text"),
        ("param_decl_name", "void F(string UsrBox) { }", "text"),
        ("method_call_arg", "Foo(UsrBox);", "text"),
        ("null_cond_prop", "var x = UsrBox?.Name;", "text"),
        # wrong case (C# is case-sensitive)
        ("wrong_case_new", "var x = new usrbox();", "text"),
        ("wrong_case_local", "usrbox x = null;", "text"),
        ("wrong_case_dot", "usrbox.Create();", "text"),
        ("wrong_case_generic", "List<usrbox> xs;", "text"),
        ("wrong_case_cast", "var a = (usrbox)x;", "text"),
        ("wrong_case_attr", "[usrbox]\nclass C {}", "text"),
        # lowercase type name before dot does not qualify for capital-before-dot rule
        ("lower_dot", "usrbox.Run();", "text"),
        # comments
        ("line_comment", "// new UsrBox()\nint x = 1;", "text"),
        ("block_comment", "/* UsrBox x = new UsrBox(); */", "text"),
        # string literals (regular, interpolated, verbatim)
        ("string_lit", 'var s = "new UsrBox()";', "literal"),
        ("interp_lit", 'var s = $"UsrBox {1}";', "literal"),
        ("verbatim_lit", 'var s = @"new UsrBox()";', "literal"),
        ("verbatim_escaped", 'var s = @"a ""UsrBox"" b";', "literal"),
        ("verbatim_multiline", 'var s = @"\nUsrBox x;\n";', "literal"),
        # non-generic comparisons, indexers, if/while, lambdas, preprocessor
        ("comparison", "if (a < UsrBox && b > 0) { }", "text"),
        ("comparison_or", "if (a < UsrBox || b > 0) { }", "text"),
        ("indexer", "var v = dict[UsrBox];", "text"),
        ("array_index", "var v = arr[UsrBox] + 1;", "text"),
        ("collection_expr", "int[] a = [UsrBox];", "text"),
        ("if_cond", "if (UsrBox) DoWork();", "text"),
        ("while_cond", "while (UsrBox) DoWork();", "text"),
        ("lambda_param", "Func<int, int> f = (UsrBox) => UsrBox + 1;", "text"),
        ("paren_dot", "var s = (UsrBox).ToString();", "text"),
        ("paren_return", "return (UsrBox);", "text"),
        ("paren_eq", "if ((UsrBox) == null) { }", "text"),
        ("preprocessor", "#region UsrBox Helper\n#endregion", "text"),
        ("linq_where", "var q = from x in UsrBox where x > 0 select x;", "text"),
        ("attr_arg", "[SomeAttr(UsrBox)]\nclass C {}", "text"),
        ("attr_arg_comma", "[SomeAttr(1, UsrBox, 2)]\nclass C {}", "text"),
    ]
    for label, code, expected in traps:
        exact = "usrbox" if label == "lower_dot" else "UsrBox"
        assert reason("Files/cs/A.cs", code, exact=exact) == expected, (label, code)

    # C# keywords are never types even when standing in a type-like slot
    for kw, code in (("public", "public class C {}"), ("static", "public static void Run() {}"), ("return", "return x;"), ("string", "public string Name { get; }")):
        masked = mask(code)
        at = masked.index(kw)
        assert not is_type_place(masked, at, at + len(kw)), (kw, code)


def test_surest_wins_within_one_file():
    assert reason("Files/cs/A.cs", '// UsrBox\nvar s = "UsrBox";\n') == "literal"
    assert reason("Files/cs/A.cs", 'var s = "UsrBox";\nvar b = new UsrBox();\n') == "type"
    assert reason("Files/cs/A.cs", 'public UsrBox UsrBox { get; }\n') == "type"
    assert reason("Files/cs/A.js", '// UsrBox\nvar s = "UsrBox";\n') == "literal"


def test_long_comment_and_long_line():
    # S1: block comment at start of file and after a string, two mentions in one string, and a long single line
    big_comment = "/*\n" + ("   // padding mentioning UsrBox here ...\n" * 500) + "*/\n"
    assert reason("Files/cs/A.cs", big_comment) == "text"
    assert reason("Files/cs/A.cs", 'var s = "x";\n' + big_comment) == "text"
    assert reason("Files/cs/A.cs", big_comment + 'var s = "UsrBox";\n') == "literal"
    assert reason("Files/cs/A.cs", 'var s = "first UsrBox and second UsrBox";\n') == "literal"
    long_line = "void F() { var x = " + " + ".join(["a + UsrBox"] * 400) + "; }\n"
    assert reason("Files/cs/A.cs", long_line) == "text"
    assert reason("Files/cs/A.cs", long_line[:-4] + "; var y = new UsrBox(); }\n") == "type"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
