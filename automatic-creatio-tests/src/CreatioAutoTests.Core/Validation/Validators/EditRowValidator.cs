using CreatioAutoTests.Execution;
using CreatioAutoTests.Frontend;

namespace CreatioAutoTests.Validation.Validators;

/// <summary>The parts of <c>edit-row &lt;code&gt; row cells set value cells [expect error "text"]</c>.</summary>
internal static class EditRowShape
{
    /// <summary>Splits the arguments after the code at the unquoted <c>set</c>; the expect tail is read as in 'insert'.</summary>
    public static bool TrySplit(ParsedCommand command, out IReadOnlyList<CommandToken> row, out IReadOnlyList<CommandToken> values,
        out (int Count, bool Expected, string? Text) expect, out string error)
    {
        row = values = Array.Empty<CommandToken>();
        expect = DataShapes.ExpectError(command);
        error = "'edit-row' reads 'edit-row <code> Column=Value;Column=Value set Column=Value;Column=Value [expect error \"<text>\"]'";
        var body = command.Arguments.Take(expect.Count).ToList();
        var at = body.FindIndex(1, t => !t.IsQuoted && t.Value.Equals("set", StringComparison.OrdinalIgnoreCase));
        if (at < 2 || at == body.Count - 1)
        {
            return false;
        }

        row = body.Skip(1).Take(at - 1).ToList();
        values = body.Skip(at + 1).ToList();
        return true;
    }
}

/// <summary>Shape of 'edit-row': the target, both cell lists, and their columns against the declared ones.</summary>
public sealed class EditRowValidator : ICommandValidator
{
    /// <summary>Validates the target, the split and both lists.</summary>
    public ValidationResult Validate(ParsedCommand command, ValidationContext context)
    {
        if (command.ArgumentCount < 4)
        {
            return ValidationResult.Fail("'edit-row' takes a code, the cells that name the row and the cells to set: 'edit-row <code> Column=Value set Column=Value'.");
        }

        var code = command.ValueAt(0)!;
        if (!context.TryResolve(code, out var target, out var resolveError))
        {
            return ValidationResult.Fail("'edit-row' cannot run: " + resolveError + ".");
        }

        if (!target.Entry.Supports(typeof(IRowEditable)))
        {
            return ValidationResult.Fail("'" + code + "' is a " + target.Entry.Definition.Type + " and its rows cannot be edited in place.");
        }

        if (!EditRowShape.TrySplit(command, out var row, out var values, out _, out var error))
        {
            return ValidationResult.Fail(error + ".");
        }

        return (RowValidation.CheckCells(code, target, row) ?? RowValidation.CheckCells(code, target, values)) is { } bad
            ? bad
            : ValidationResult.Ok(target);
    }
}
