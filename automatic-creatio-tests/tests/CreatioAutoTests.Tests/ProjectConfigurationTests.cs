using CreatioAutoTests.Analysis;
using CreatioAutoTests.Runner;
using Microsoft.Extensions.Logging.Abstractions;

namespace CreatioAutoTests.Tests;

[NonParallelizable]
public sealed class ProjectConfigurationTests
{
    [Test]
    public void Resolves_configuration_in_order_and_warns_only_for_shared()
    {
        using var warnings = new StringWriter();
        var root = Directory.CreateTempSubdirectory();
        const string variable = "CREATIO_TESTS_CONFIG";
        var original = Environment.GetEnvironmentVariable(variable);
        try
        {
            var project = Path.Combine(root.FullName, "project.json");
            File.WriteAllText(project, """{"package":{"workspace":"UsrPkg"}}""");
            var explicitFolder = Path.Combine(root.FullName, "explicit");
            var environmentFolder = Path.Combine(root.FullName, "environment");
            var projectFolder = Path.Combine(root.FullName, "UsrPkg", "tests", ".config");
            var shared = Path.Combine(root.FullName, "Configuration");

            Environment.SetEnvironmentVariable(variable, environmentFolder);
            var explicitArgs = CliArguments.Parse(["--config", explicitFolder, "--project", project, "schemas"]);
            Assert.That(explicitArgs.KnownCommand, Is.EqualTo("schemas"));
            Assert.That(explicitArgs.SchemasError(), Is.Null);
            Assert.That(EnvironmentSelection.ConfigurationFolder(root.FullName, explicitArgs, warnings), Is.EqualTo((explicitFolder, false)));

            var projectArgs = CliArguments.Parse(["--project", project]);
            Assert.That(EnvironmentSelection.ConfigurationFolder(root.FullName, projectArgs, warnings), Is.EqualTo((environmentFolder, false)));

            Environment.SetEnvironmentVariable(variable, null);
            Assert.That(EnvironmentSelection.ConfigurationFolder(root.FullName, projectArgs, warnings), Is.EqualTo((projectFolder, false)));
            Assert.That(warnings.ToString(), Is.Empty);
            Assert.That(EnvironmentSelection.ConfigurationFolder(root.FullName, CliArguments.Parse([]), warnings), Is.EqualTo((shared, true)));
            Assert.That(warnings.ToString().TrimEnd(), Is.EqualTo("shared configuration: " + shared));
            Assert.Throws<ArgumentException>(() => EnvironmentSelection.ConfigurationFolder(root.FullName, CliArguments.Parse(["--config", "--project", project]), warnings));
            File.WriteAllText(project, """{"package":{}}""");
            Assert.Throws<InvalidOperationException>(() => EnvironmentSelection.ConfigurationFolder(root.FullName, projectArgs, warnings));
        }
        finally
        {
            Environment.SetEnvironmentVariable(variable, original);
            root.Delete(recursive: true);
        }
    }

    [Test]
    public void Analysis_keeps_an_existing_page_with_zero_discovered_controls_unless_forced()
    {
        var root = Directory.CreateTempSubdirectory();
        try
        {
            var page = new PageAnalysis { PageName = "UsrOrderPage", Url = "#Card/UsrOrderPage", Elements = [], UnknownControls = [] };
            var writer = new PageConfigWriter(NullLogger<PageConfigWriter>.Instance);
            var file = Path.Combine(root.FullName, page.PageName + ".json");
            PageAnalysisService.Write(page, writer, root.FullName, keepMissing: false, force: false);
            var original = File.ReadAllText(file) + Environment.NewLine;
            File.WriteAllText(file, original);

            var error = Assert.Throws<PageAnalysisRefusedException>(() =>
                PageAnalysisService.Write(page, writer, root.FullName, keepMissing: false, force: false));
            Assert.That(error!.Message, Is.EqualTo("analyse: UsrOrderPage has 0 controls, the file kept; open a record (`#Card/UsrOrderPage/<id>`) or pass --force"));
            Assert.That(File.ReadAllText(file), Is.EqualTo(original));

            PageAnalysisService.Write(page, writer, root.FullName, keepMissing: false, force: true);
            Assert.That(File.ReadAllText(file), Is.Not.EqualTo(original));
        }
        finally
        {
            root.Delete(recursive: true);
        }
    }
}
