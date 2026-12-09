using System.Diagnostics;
using System.Globalization;
using System.Text.RegularExpressions;
using CreatioAutoTests.Execution;
using CreatioAutoTests.Session;
using CreatioAutoTests.Validation.Validators;

namespace CreatioAutoTests.Commands;

/// <summary>
/// Calls an endpoint of the application and asserts the status and fields of the answer (S67-T05):
///   http GET 0/rest/UsrOrderService/GetOrder?number=$num as Supervisor expect 200 json status=Open
///   http GET 0/rest/UsrOrderService/GetOrder?number=1 anonymous expect 401
///   http GET 0/odata/UsrOrder($O) expect 200 remember UsrNumber as $num
/// The request goes in the user's session of the run with the <c>BPMCSRF</c> header, or with no cookie at all.
/// </summary>
[Command("http", Validator = typeof(HttpValidator), Usage = "http " + HttpShapes.Usage)]
public sealed class HttpCommand : ICommand
{
    /// <summary>Sends the request and checks the answer.</summary>
    public async Task ExecuteAsync(CommandContext context, CancellationToken cancellationToken = default)
    {
        HttpShapes.Read(context.Command, 0, expectRequired: true, out var call);
        var answer = await context.Session.SendHttpAsync(call.Method, HttpLines.Path(context, call, null), call.User, call.Anonymous,
            HttpLines.Body(context, call, null), cancellationToken).ConfigureAwait(false);
        var failure = HttpShapes.Failure(call, answer, (v, quoted) => HttpLines.Value(context, v, quoted, null));
        if (failure is not null)
        {
            throw new CommandFailedException(failure);
        }

        if (call.Remember is { } kept)
        {
            context.Session.Variables[kept.Name] = answer.Field(kept.Field)
                                                    ?? throw new CommandFailedException("the answer has no '" + kept.Field + "' to remember: " + answer.Describe());
        }
    }
}

/// <summary>
/// Sends the same request from N threads at once, each in a session of its own signed in before any request goes, with <c>{i}</c> the
/// thread's number (1 to N); the answers are kept for 'check-parallel' (S67-T05):
///   parallel 20 http POST 0/odata/UsrOrder as Supervisor body {"UsrName":"UsrTest {i}"} expect 201
/// With 'expect' or 'json' every thread must meet them, and the line lists the threads that did not.
/// </summary>
[Command("parallel", Validator = typeof(ParallelValidator), Usage = "parallel <N> http " + HttpShapes.Usage)]
public sealed class ParallelCommand : ICommand
{
    /// <summary>Runs the threads, keeps the answers and checks each.</summary>
    public async Task ExecuteAsync(CommandContext context, CancellationToken cancellationToken = default)
    {
        var n = int.Parse(context.Command.ValueAt(0)!, CultureInfo.InvariantCulture);
        HttpShapes.Read(context.Command, 2, expectRequired: false, out var call);
        var requests = Enumerable.Range(1, n).Select(i => (HttpLines.Path(context, call, i), HttpLines.Body(context, call, i))).ToArray();

        var clock = Stopwatch.StartNew();
        var answers = await context.Session.SendParallelAsync(call.Method, requests, call.User, call.Anonymous, cancellationToken).ConfigureAwait(false);
        clock.Stop();

        context.Session.ParallelAnswers.Clear();
        foreach (var answer in answers)
        {
            context.Session.ParallelAnswers.Add(answer);
        }

        context.Session.DevNotes.Add("parallel: line " + context.Command.LineNumber + ": " + n + " thread(s), " +
                                     string.Join(", ", answers.GroupBy(a => a.Status).OrderBy(g => g.Key).Select(g => g.Key + " x" + g.Count())) +
                                     ", " + clock.ElapsedMilliseconds.ToString(CultureInfo.InvariantCulture) + " ms");

        var failed = answers
            .Select((a, i) => (Thread: i + 1, Why: HttpShapes.Failure(call, a, (v, quoted) => HttpLines.Value(context, v, quoted, i + 1))))
            .Where(f => f.Why is not null).ToArray();
        if (failed.Length > 0)
        {
            throw new CommandFailedException(failed.Length + " of " + n + " thread(s) failed: " +
                                             string.Join("; ", failed.Take(10).Select(f => "thread " + f.Thread + ": " + f.Why)) +
                                             (failed.Length > 10 ? "; ..." : string.Empty));
        }
    }
}

/// <summary>
/// Asserts over the answers of the last 'parallel' line (S67-T05):
///   check-parallel distinct UsrNumber             every 2xx answer has the field, and no two share its value
///   check-parallel matches UsrNumber "^ORD-\d+$"  every 2xx answer's field matches the regex
///   check-parallel count 201 eq 20                how many answers had the status
/// </summary>
[Command("check-parallel", Validator = typeof(CheckParallelValidator),
    Usage = "check-parallel distinct <field> | matches <field> \"<regex>\" | count <status> eq|ne|gt|ge|lt|le <n>")]
public sealed class CheckParallelCommand : ICommand
{
    /// <summary>Checks the kept answers.</summary>
    public Task ExecuteAsync(CommandContext context, CancellationToken cancellationToken = default)
    {
        var answers = context.Session.ParallelAnswers;
        if (answers.Count == 0)
        {
            throw new CommandFailedException("no 'parallel' line ran before this one.");
        }

        var form = context.Command.ValueAt(0)!.ToLowerInvariant();
        if (form == "count")
        {
            var status = int.Parse(context.Command.ValueAt(1)!, CultureInfo.InvariantCulture);
            var op = context.Command.ValueAt(2)!.ToLowerInvariant();
            var actual = answers.Count(a => a.Status == status).ToString(CultureInfo.InvariantCulture);
            if (!ValueComparer.Satisfies(Frontend.ValueKind.Number, actual, context.Command.ValueAt(3)!, op))
            {
                throw new CommandFailedException(actual + " of " + answers.Count + " answer(s) had " + status + ", which is not " + op + " " +
                                                 context.Command.ValueAt(3) + "; the statuses: " + Statuses(answers) + "." + FirstOther(answers, status));
            }

            return Task.CompletedTask;
        }

        var field = context.Command.ValueAt(1)!;
        var good = answers.Select((a, i) => (Thread: i + 1, Answer: a)).Where(t => t.Answer.Status is >= 200 and <= 299).ToArray();
        if (good.Length == 0)
        {
            throw new CommandFailedException("no thread got a 2xx answer; the statuses: " + Statuses(answers) + "." + FirstOther(answers, -1));
        }

        var values = good.Select(t => (t.Thread, Value: t.Answer.Field(field))).ToArray();
        var missing = values.Where(v => v.Value is null).Select(v => v.Thread).ToArray();
        if (missing.Length > 0)
        {
            throw new CommandFailedException("the answer of thread(s) " + string.Join(", ", missing.Take(10)) + " has no '" + field + "': " +
                                             good.First(t => t.Thread == missing[0]).Answer.Describe());
        }

        if (form == "distinct")
        {
            var repeated = values.GroupBy(v => v.Value, StringComparer.Ordinal).Where(g => g.Count() > 1)
                .Select(g => "\"" + g.Key + "\" in threads " + string.Join(", ", g.Select(v => v.Thread))).ToArray();
            if (repeated.Length > 0)
            {
                throw new CommandFailedException(field + " repeats in " + values.Length + " 2xx answer(s): " + string.Join("; ", repeated.Take(10)) + ".");
            }

            return Task.CompletedTask;
        }

        var pattern = new Regex(context.Command.ValueAt(2)!, RegexOptions.CultureInvariant);
        var off = values.Where(v => !pattern.IsMatch(v.Value!)).ToArray();
        if (off.Length > 0)
        {
            throw new CommandFailedException(field + " does not match \"" + pattern + "\" in " + off.Length + " answer(s): " +
                                             string.Join(", ", off.Take(10).Select(v => "thread " + v.Thread + " \"" + v.Value + "\"")) + ".");
        }

        return Task.CompletedTask;
    }

    private static string Statuses(IEnumerable<HttpAnswer> answers) =>
        string.Join(", ", answers.GroupBy(a => a.Status).OrderBy(g => g.Key).Select(g => g.Key + " x" + g.Count()));

    // The first answer of another status says why the others went wrong (a refusal's reason, a login page).
    private static string FirstOther(IEnumerable<HttpAnswer> answers, int status) =>
        answers.FirstOrDefault(a => a.Status != status) is { } other ? " First other answer: " + other.Describe() : string.Empty;
}

/// <summary>The substitutions of a request line: <c>{i}</c> the thread, <c>$name</c> the case's values, a relative date.</summary>
internal static class HttpLines
{
    public static string Path(CommandContext context, HttpCall call, int? thread) =>
        context.Substitute(Thread(call.Path, thread));

    // $name is replaced inside the JSON's strings too: the body is one text, not a list of quoted values.
    public static string? Body(CommandContext context, HttpCall call, int? thread) =>
        call.Body is null ? null : CaseVariables.ResolveDatesInJson(context.Substitute(Thread(call.Body, thread)));

    public static string Value(CommandContext context, string written, bool quoted, int? thread) =>
        quoted ? Thread(written, thread) : context.Substitute(Thread(written, thread));

    private static string Thread(string text, int? thread) =>
        thread is null ? text : text.Replace(HttpShapes.Thread, thread.Value.ToString(CultureInfo.InvariantCulture), StringComparison.Ordinal);
}
