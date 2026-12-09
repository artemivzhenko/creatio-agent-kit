using System.Security.Cryptography;
using System.Text;
using CreatioAutoTests.Execution;

namespace CreatioAutoTests.Runner;

internal sealed class RunProvenance(string platformVersion, string baseUrl)
{
    private readonly Guid _id = Guid.NewGuid();
    private readonly DateTime _started = DateTime.UtcNow;
    private readonly Dictionary<string, string> _hashes = new(StringComparer.Ordinal);
    private DateTime _ended;

    internal void RecordCase(string path, byte[] bytes) => _hashes[path] = Hash(bytes);

    internal RunProvenance Finish()
    {
        _ended = DateTime.UtcNow;
        return this;
    }

    internal static string Result(TestCaseResult testCase) =>
        !testCase.IsValid || testCase.RunError is not null ? "blocked" : testCase.Success ? "passed" : "failed";

    internal void Append(StringBuilder text, IReadOnlyList<TestCaseResult> cases, string result)
    {
        text.AppendLine().AppendLine("--- provenance ---");
        text.AppendLine("runner: CreatioAutoTests " + typeof(RunProvenance).Assembly.GetName().Version);
        text.AppendLine(FormattableString.Invariant($"run: {_id:D}  started: {_started:O}  ended: {_ended:O}"));
        foreach (var testCase in cases)
        {
            var path = Path.GetRelativePath(Directory.GetCurrentDirectory(), testCase.FilePath).Replace(Path.DirectorySeparatorChar, '/');
            text.AppendLine($"case: {path}  sha256: {_hashes[testCase.FilePath]}");
        }

        var hostHash = Uri.TryCreate(baseUrl, UriKind.Absolute, out var uri) && uri.Host.Length > 0
            ? Hash(Encoding.UTF8.GetBytes(uri.IdnHost.ToLowerInvariant()))
            : "unknown";
        text.AppendLine($"site: {platformVersion} {hostHash}");
        text.AppendLine(FormattableString.Invariant(
            $"result: {result}  steps: {cases.Sum(c => c.Outcomes.Count)} failed: {cases.Sum(c => c.Failures.Count())}"));
    }

    private static string Hash(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
}
