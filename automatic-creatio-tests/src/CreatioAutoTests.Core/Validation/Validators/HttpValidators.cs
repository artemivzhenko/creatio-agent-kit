using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;
using CreatioAutoTests.Execution;

namespace CreatioAutoTests.Validation.Validators;

/// <summary>
/// One request as an 'http' or 'parallel' line writes it:
/// <c>GET|POST|PATCH|DELETE &lt;path&gt; [as &lt;user&gt;|anonymous] [body &lt;json&gt;] expect &lt;status&gt; [json &lt;field&gt;=&lt;value&gt; ...]</c>.
/// </summary>
/// <param name="Method">The HTTP method, upper case.</param>
/// <param name="Path">The path under the application root, as written (<c>$name</c>, <c>{i}</c> not yet substituted).</param>
/// <param name="User">The user after <c>as</c>, or null for the case's user.</param>
/// <param name="Anonymous">The request goes with no cookie.</param>
/// <param name="Body">The JSON body as written, or null.</param>
/// <param name="Expect">The expected status, or null (a 'parallel' line may leave it to 'check-parallel count').</param>
/// <param name="Fields">The <c>json field=value</c> asserts: the dotted path, the value, whether the value was quoted.</param>
/// <param name="Remember">The <c>remember &lt;field&gt; as $name</c> of an 'http' line: the field of the answer kept in a case variable, or null.</param>
public sealed record HttpCall(string Method, string Path, string? User, bool Anonymous, string? Body, int? Expect,
    IReadOnlyList<(string Field, string Value, bool Quoted)> Fields, (string Field, string Name)? Remember = null);

/// <summary>The shape of a request line, read the same way by the validators and the commands (S67-T05).</summary>
public static class HttpShapes
{
    /// <summary>The methods a request line takes.</summary>
    public static readonly IReadOnlySet<string> Methods = new HashSet<string> { "GET", "POST", "PATCH", "DELETE" };

    /// <summary>The thread number in a 'parallel' line's path, body and expected values: 1 to N.</summary>
    public const string Thread = "{i}";

    /// <summary>The usage of the request part.</summary>
    public const string Usage = "GET|POST|PATCH|DELETE <path> [as <user>|anonymous] [body <json>] expect <status> [json <field>=<value> ...] [remember <field> as $name]";

    /// <summary>Reads the request that starts at argument <paramref name="start"/>; the error, or null with the request in <paramref name="call"/>.</summary>
    public static string? Read(ParsedCommand command, int start, bool expectRequired, out HttpCall call)
    {
        call = null!;
        var args = command.Arguments;
        var keyword = command.Keyword.ToLowerInvariant();
        if (args.Count < start + 2)
        {
            return "'" + keyword + "' reads '" + keyword + " " + (start > 0 ? "<N> http " : string.Empty) + Usage + "'.";
        }

        var method = args[start].Value.ToUpperInvariant();
        if (args[start].IsQuoted || !Methods.Contains(method))
        {
            return "'" + args[start].Value + "' is not a method of '" + keyword + "': GET, POST, PATCH or DELETE.";
        }

        var path = args[start + 1].Value;
        if (path.Contains("://", StringComparison.Ordinal) || path.Length == 0)
        {
            return "The path of '" + keyword + "' is relative to the application root ('0/rest/...', '0/odata/...', 'ServiceModel/...'), not '" + path + "'.";
        }

        var i = start + 2;
        string? user = null;
        var anonymous = false;
        if (Is(args, i, "as"))
        {
            if (i + 1 >= args.Count)
            {
                return "'as' names a configured user.";
            }

            user = args[i + 1].Value;
            i += 2;
        }
        else if (Is(args, i, "anonymous"))
        {
            anonymous = true;
            i++;
        }

        string? body = null;
        if (Is(args, i, "body"))
        {
            var end = i + 1;
            while (end < args.Count && !Is(args, end, "expect") && !Is(args, end, "json"))
            {
                end++;
            }

            if (end == i + 1)
            {
                return "'body' is followed by the JSON of the request.";
            }

            body = string.Join(" ", args.Skip(i + 1).Take(end - i - 1).Select(a => a.Raw ?? a.Value));
            var error = JsonError(body);
            if (error is not null)
            {
                return "The body is not JSON: " + error;
            }

            i = end;
        }

        int? expect = null;
        if (Is(args, i, "expect"))
        {
            if (i + 1 >= args.Count || !int.TryParse(args[i + 1].Value, NumberStyles.None, CultureInfo.InvariantCulture, out var status) || status is < 100 or > 599)
            {
                return "'expect' is followed by an HTTP status, 100 to 599.";
            }

            expect = status;
            i += 2;
        }
        else if (expectRequired)
        {
            return "'" + keyword + "' needs 'expect <status>': " + Usage + ".";
        }

        var fields = new List<(string, string, bool)>();
        (string, string)? remember = null;
        while (i < args.Count)
        {
            if (Is(args, i, "remember") && remember is null && start == 0)
            {
                if (i + 3 >= args.Count || !Is(args, i + 2, "as") || !args[i + 3].Value.StartsWith('$') || args[i + 3].Value.Length < 2)
                {
                    return "'remember' reads 'remember <field> as $name'.";
                }

                remember = (args[i + 1].Value, CaseVariables.NameOf(args[i + 3].Value));
                i += 4;
                continue;
            }

            if (!Is(args, i, "json"))
            {
                return "'" + args[i].Value + "' is not understood here; after 'expect <status>' come 'json <field>=<value>' asserts" +
                       (start == 0 ? " and 'remember <field> as $name'." : ".");
            }

            i++;
            var before = fields.Count;
            while (i < args.Count && !Is(args, i, "json") && !Is(args, i, "remember"))
            {
                var eq = args[i].Value.IndexOf('=');
                if (eq <= 0 || args[i].Value[..eq].Contains(' '))
                {
                    return "'json' takes '<field>=<value>' (a dotted path into the answer: 'error', 'value.0.UsrName'), not '" + args[i].Value + "'.";
                }

                fields.Add((args[i].Value[..eq], args[i].Value[(eq + 1)..], args[i].IsQuoted));
                i++;
            }

            if (fields.Count == before)
            {
                return "'json' is followed by one or more '<field>=<value>'.";
            }
        }

        call = new HttpCall(method, path, user, anonymous, body, expect, fields, remember);
        return null;
    }

    /// <summary>Why the answer does not meet the line's <c>expect</c> and <c>json</c> asserts, or null when it does.</summary>
    /// <param name="call">The request line.</param>
    /// <param name="answer">What it got back.</param>
    /// <param name="value">Resolves an expected value as written (substitution of <c>$name</c>, a relative date, <c>{i}</c>); the flag says it was quoted.</param>
    public static string? Failure(HttpCall call, Session.HttpAnswer answer, Func<string, bool, string> value)
    {
        if (call.Expect is { } expect && answer.Status != expect)
        {
            return "expected " + expect + ", got " + answer.Describe();
        }

        foreach (var (field, written, quoted) in call.Fields)
        {
            var expected = value(written, quoted);
            var actual = answer.Field(field);
            if (actual is null)
            {
                return "the answer has no '" + field + "': " + answer.Describe();
            }

            if (!Same(actual, expected))
            {
                return "'" + field + "' is \"" + actual + "\", not \"" + expected + "\": " + answer.Describe();
            }
        }

        return null;
    }

    /// <summary>Two numbers compare as numbers (<c>2</c> and <c>2.00</c>), anything else as exact text.</summary>
    private static bool Same(string actual, string expected) =>
        decimal.TryParse(actual, NumberStyles.Number, CultureInfo.InvariantCulture, out var a) &&
        decimal.TryParse(expected, NumberStyles.Number, CultureInfo.InvariantCulture, out var e)
            ? a == e
            : string.Equals(actual, expected, StringComparison.Ordinal);

    // A body may hold $name and {i}, replaced at run time; they are stood in for before the parse so the JSON around them is checked.
    private static string? JsonError(string body)
    {
        var probe = CaseVariables.Reference.Replace(body.Replace(Thread, "1", StringComparison.Ordinal), "0");
        try
        {
            using var _ = JsonDocument.Parse(probe);
            return null;
        }
        catch (JsonException ex)
        {
            return ex.Message;
        }
    }

    private static bool Is(IReadOnlyList<CommandToken> args, int index, string word) =>
        index < args.Count && !args[index].IsQuoted && string.Equals(args[index].Value, word, StringComparison.OrdinalIgnoreCase);
}

/// <summary>Shape of 'http': a request, its expected status and the JSON asserts; the user after 'as' is a configured one.</summary>
public sealed class HttpValidator : ICommandValidator
{
    /// <summary>Validates the request words, the body JSON and the user.</summary>
    public ValidationResult Validate(ParsedCommand command, ValidationContext context) =>
        HttpRequestValidation.Check(command, 0, expectRequired: true, context);
}

/// <summary>Shape of 'parallel': <c>parallel &lt;N&gt; http ...</c>, N from 1 to <see cref="Limit"/>; 'expect' is optional there.</summary>
public sealed class ParallelValidator : ICommandValidator
{
    /// <summary>The most threads a line runs.</summary>
    public const int Limit = 100;

    /// <summary>Validates the thread count and the request.</summary>
    public ValidationResult Validate(ParsedCommand command, ValidationContext context)
    {
        if (command.ArgumentCount < 2 || !int.TryParse(command.ValueAt(0), NumberStyles.None, CultureInfo.InvariantCulture, out var n) || n is < 1 or > Limit ||
            !string.Equals(command.ValueAt(1), "http", StringComparison.OrdinalIgnoreCase))
        {
            return ValidationResult.Fail("'parallel' reads 'parallel <N> http " + HttpShapes.Usage + "', N from 1 to " + Limit + ".");
        }

        return HttpRequestValidation.Check(command, 2, expectRequired: false, context);
    }
}

/// <summary>
/// Shape of 'check-parallel': <c>distinct &lt;field&gt;</c>, <c>matches &lt;field&gt; "&lt;regex&gt;"</c> or
/// <c>count &lt;status&gt; eq|ne|gt|ge|lt|le &lt;n&gt;</c>; the regex is compiled here.
/// </summary>
public sealed class CheckParallelValidator : ICommandValidator
{
    /// <summary>Validates one of the three forms.</summary>
    public ValidationResult Validate(ParsedCommand command, ValidationContext context)
    {
        var form = command.ValueAt(0)?.ToLowerInvariant();
        var ok = form switch
        {
            "distinct" => command.ArgumentCount == 2,
            "matches" => command.ArgumentCount == 3 && Compiles(command.ValueAt(2)!),
            "count" => command.ArgumentCount == 4 && int.TryParse(command.ValueAt(1), NumberStyles.None, CultureInfo.InvariantCulture, out _) &&
                       DataShapes.OrderOperators.Contains(command.ValueAt(2)!.ToLowerInvariant()) &&
                       int.TryParse(command.ValueAt(3), NumberStyles.None, CultureInfo.InvariantCulture, out _),
            _ => false,
        };

        return ok
            ? ValidationResult.Ok()
            : ValidationResult.Fail("'check-parallel' reads 'check-parallel distinct <field>', 'check-parallel matches <field> \"<regex>\"' (a valid regex) " +
                                    "or 'check-parallel count <status> eq|ne|gt|ge|lt|le <n>'.");
    }

    private static bool Compiles(string pattern)
    {
        try
        {
            _ = new Regex(pattern, RegexOptions.CultureInvariant);
            return true;
        }
        catch (ArgumentException)
        {
            return false;
        }
    }
}

internal static class HttpRequestValidation
{
    public static ValidationResult Check(ParsedCommand command, int start, bool expectRequired, ValidationContext context)
    {
        var error = HttpShapes.Read(command, start, expectRequired, out var call);
        if (error is not null)
        {
            return ValidationResult.Fail(error);
        }

        if (call.User is not null && !context.KnownUsers.Contains(call.User))
        {
            return ValidationResult.Fail("User '" + call.User + "' is not configured. Known users: " +
                                         string.Join(", ", context.KnownUsers.OrderBy(u => u, StringComparer.OrdinalIgnoreCase)) + ".");
        }

        return call.Remember is { } kept ? ValidationResult.Ok().WithVariable(new VariableEffect(kept.Name)) : ValidationResult.Ok();
    }
}
