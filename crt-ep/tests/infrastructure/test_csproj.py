"""What a project file refers to, however it is written."""

from crt_ep.infrastructure.files.csproj import inputs_of, references_of


def test_what_a_project_refers_to():
    """As XML, for it can be written in many ways. One that is none names nobody knows what."""
    for written in ("<Project><PackageReference Include='UsrLib' /></Project>", "<Project><ItemGroup><PackageReference\n  Version = '1'\n  Include = 'UsrLib'></PackageReference></ItemGroup></Project>",
                    '\ufeff<?xml version="1.0"?><Project><!-- <Reference Include="No"/> --><Reference Include="UsrLib"/></Project>', '<Project xmlns="http://x/2003"><PackageReference Update="UsrLib" /></Project>'):
        assert references_of(written) == [("UsrLib", "")], written
    both = '<Project><Reference Include="A; B"><HintPath>Libs/A.dll</HintPath></Reference><ProjectReference Include="../C.csproj" HintPath="x"/><Compile Include="D.cs"/></Project>'
    assert references_of(both) == [("A", "Libs/A.dll"), ("B", "Libs/A.dll"), ("../C.csproj", "x")]
    assert references_of("<Project/>") == [] and references_of("<Project>") is None is references_of("")


def test_which_files_a_project_names():
    """Every element that names one, several in one word; what it takes out again it does not name."""
    written = '\ufeff<Project xmlns="http://x/2003"><ItemGroup><Compile Include="a.cs; bin\\b%20%3bb.cs;" /><None Update="c" /><Content Remove="d" /></ItemGroup><Reference Include="E"><HintPath>\n bin/E.dll </HintPath></Reference></Project>'
    assert inputs_of(written) == ("a.cs", "bin\\b ;b.cs", "c", "E", "bin/E.dll") and inputs_of("<Project/>") == () and inputs_of("<Project>") is None


if __name__ == "__main__":
    test_which_files_a_project_names()
    print("ok test_which_files_a_project_names")
    test_what_a_project_refers_to()
    print("ok test_what_a_project_refers_to")
