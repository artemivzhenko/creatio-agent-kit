namespace CreatioAutoTests.Runner;

/// <summary>An analysis found no controls and kept the existing page file.</summary>
public sealed class PageAnalysisRefusedException : InvalidOperationException
{
    /// <summary>Reports which page was kept and how to retry the analysis.</summary>
    public PageAnalysisRefusedException(string page)
        : base($"analyse: {page} has 0 controls, the file kept; open a record (`#Card/{page}/<id>`) or pass --force")
    {
    }
}
