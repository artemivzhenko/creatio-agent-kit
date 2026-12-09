using System.Globalization;
using System.Text.Json;

namespace CreatioAutoTests.Session;

/// <summary>What one request of an <c>http</c> or <c>parallel</c> line got back: the status, the body and the request as the report names it.</summary>
/// <param name="Status">The HTTP status; 0 when the request never got an answer (the message is then the body).</param>
/// <param name="Body">The answer's body as text.</param>
/// <param name="Request">The request, <c>GET 0/rest/UsrOrderService/Get?number=1 as Supervisor</c>.</param>
public sealed record HttpAnswer(int Status, string Body, string Request)
{
    /// <summary>
    /// The value at a dotted path into the JSON body (<c>error</c>, <c>value.0.UsrName</c>; a number is an array index) as text:
    /// a string as itself, a number, <c>true</c>, <c>false</c> and <c>null</c> as written, an object or array as JSON. Null when the body is
    /// not JSON or the path leads nowhere. A property is matched by name, case-blind when no exact match exists.
    /// </summary>
    public string? Field(string path)
    {
        JsonDocument document;
        try
        {
            document = JsonDocument.Parse(Body);
        }
        catch (JsonException)
        {
            return null;
        }

        using (document)
        {
            var node = document.RootElement;
            foreach (var part in path.Split('.'))
            {
                if (node.ValueKind == JsonValueKind.Array && int.TryParse(part, NumberStyles.None, CultureInfo.InvariantCulture, out var index))
                {
                    if (index >= node.GetArrayLength())
                    {
                        return null;
                    }

                    node = node[index];
                    continue;
                }

                if (node.ValueKind != JsonValueKind.Object)
                {
                    return null;
                }

                if (!node.TryGetProperty(part, out var next))
                {
                    var match = node.EnumerateObject().FirstOrDefault(p => string.Equals(p.Name, part, StringComparison.OrdinalIgnoreCase));
                    if (match.Value.ValueKind == JsonValueKind.Undefined)
                    {
                        return null;
                    }

                    next = match.Value;
                }

                node = next;
            }

            return node.ValueKind switch
            {
                JsonValueKind.String => node.GetString(),
                JsonValueKind.Null => "null",
                _ => node.GetRawText(),
            };
        }
    }

    /// <summary>The answer for a failure message: the status, the first 300 characters of the body and the request.</summary>
    public string Describe() =>
        (Status == 0 ? "no answer" : Status.ToString(CultureInfo.InvariantCulture)) + ": " +
        (Body.Length > 300 ? Body[..300] + "..." : Body).ReplaceLineEndings(" ") + " (" + Request + ")";
}
