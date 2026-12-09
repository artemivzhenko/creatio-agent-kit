using CreatioAutoTests.Execution;
using CreatioAutoTests.Validation.Validators;
using Microsoft.Extensions.Logging;

namespace CreatioAutoTests.Commands;

/// <summary>
/// Starts a business process over the process engine service and keeps its result parameters for
/// the 'check-result' lines that follow. No browser is involved: this is the backend tier of a
/// case, which is why a process case can run without a page ever being opened.
/// </summary>
[Command("start",
    Validator = typeof(ProcessStartValidator),
    Usage = "start <process> [with Param=Value;Param=Value] [expect error \"<text>\"]")]
public sealed class StartCommand : ICommand
{
    /// <summary>Starts the validated process with its assignments and stores the outcome in the session.</summary>
    public async Task ExecuteAsync(CommandContext context, CancellationToken cancellationToken = default)
    {
        var name = context.Command.ValueAt(0)!;
        var values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var expect = DataShapes.ExpectError(context.Command);

        if (expect.Count > 2)
        {
            // the case's $name values are substituted (S62-T06 row 9: the alias of an insert went to RunProcess as text)
            foreach (var assignment in context.Assignments(context.Command.Arguments.Skip(2).Take(expect.Count - 2)))
            {
                values[assignment.Column] = !assignment.Quoted && context.Session.StaticValues.TryGetValue(assignment.Value, out var staticValue)
                    ? staticValue
                    : assignment.Value;
            }
        }

        if (expect.Expected)
        {
            await ExpectRefusalAsync(context, name, values, expect.Text, cancellationToken).ConfigureAwait(false);
            return;
        }

        var run = await context.Session.StartProcessAsync(name, values, cancellationToken).ConfigureAwait(false);

        if (!run.Success)
        {
            throw new CommandFailedException("'" + name + "' did not start: " + run.Error);
        }

        context.Logger.LogInformation("Started {Process} ({ProcessId}): {Results}.",
            name, run.ProcessId, string.Join(", ", run.Results.Select(r => r.Key + "=" + r.Value)));
    }

    /// <summary>
    /// The start must be refused (S67-T05): the engine answers HTTP 200 with <c>success: false</c> and the reason ("You don't have permissions
    /// to run this business process", P-1.20), or the call itself fails; the reason must hold the text, case-blind. A started process fails the line.
    /// </summary>
    private static async Task ExpectRefusalAsync(CommandContext context, string name, IReadOnlyDictionary<string, string> values, string? text,
        CancellationToken cancellationToken)
    {
        string reason;
        try
        {
            var run = await context.Session.StartProcessAsync(name, values, cancellationToken).ConfigureAwait(false);
            if (run.Success)
            {
                throw new CommandFailedException("expected the start of '" + name + "' to be refused" + (text is null ? string.Empty : " with \"" + text + "\"") +
                                                 " but the process started: " + run.ProcessId);
            }

            reason = run.Error ?? string.Empty;
        }
        catch (InvalidOperationException ex) when (!ex.Message.StartsWith("Creatio refused the login", StringComparison.Ordinal))
        {
            reason = ex.Message;
        }

        if (text is not null && !reason.Contains(text, StringComparison.OrdinalIgnoreCase))
        {
            throw new CommandFailedException("expected the start of '" + name + "' to be refused with \"" + text + "\" but it was refused with: " + reason);
        }
    }
}
