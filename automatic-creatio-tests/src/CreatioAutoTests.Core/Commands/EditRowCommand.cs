using CreatioAutoTests.Execution;
using CreatioAutoTests.Frontend;
using CreatioAutoTests.Validation.Validators;

namespace CreatioAutoTests.Commands;

/// <summary>
/// Edits cells of an existing row of a grid that takes edits in place and saves the change (S67-T07).
///   edit-row Contracts Account=UsrTest_A set Status=Active
///   edit-row Contracts Account=UsrTest_A set Status=Active expect error "needs a line"
/// The row is named by its cells; the cells to change follow <c>set</c>. Without <c>expect error</c> a refusal fails the line;
/// with it the refusal is the pass, its text is read from the toast, the dialog or the messages under the controls, and the
/// grid's changes are discarded so the next line starts from the saved state.
/// </summary>
[Command("edit-row",
    Validator = typeof(EditRowValidator),
    SupportedTargets = new[] { typeof(IRowEditable) },
    Usage = "edit-row <code> Column=Value;Column=Value set Column=Value;Column=Value [expect error \"<text>\"]")]
public sealed class EditRowCommand : ICommand
{
    /// <summary>Enters the values and saves; checks the refusal the line expects.</summary>
    public async Task ExecuteAsync(CommandContext context, CancellationToken cancellationToken = default)
    {
        if (!EditRowShape.TrySplit(context.Command, out var row, out var values, out var expect, out var error))
        {
            throw new CommandFailedException("'" + context.Command.RawText + "' passed validation but cannot be read: " + error + ".");
        }

        var grid = context.Target<IRowEditable>();
        var shown = await grid.EditRowAsync(RowCommands.Cells(context, row), RowCommands.Cells(context, values), expect.Text, cancellationToken).ConfigureAwait(false);
        if (!expect.Expected)
        {
            if (shown.Length > 0)
            {
                throw new CommandFailedException("'" + grid.Code + "' refused the change: " + shown);
            }

            return;
        }

        if (expect.Text is not null && !shown.Contains(expect.Text, StringComparison.OrdinalIgnoreCase))
        {
            throw new CommandFailedException("expected the refusal \"" + expect.Text + "\", the page showed: " +
                                             (shown.Length == 0 ? "nothing (the change was saved, or no message appeared)" : shown));
        }

        if (expect.Text is null && shown.Length == 0)
        {
            throw new CommandFailedException("expected a refusal, the page showed nothing (the change was saved, or no message appeared)");
        }
    }
}
