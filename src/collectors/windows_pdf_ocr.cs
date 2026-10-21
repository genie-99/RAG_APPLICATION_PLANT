// Read-only PDF rendering and OCR using the Windows SDK already on this PC.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using Windows.Data.Pdf;
using Windows.Foundation;
using Windows.Globalization;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;
using Windows.Storage;
using Windows.Storage.Streams;

internal class WindowsPdfOcr
{
    private static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        try
        {
            Run(args);
            return 0;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error.Message);
            return 1;
        }
    }

    private static void Wait(IAsyncInfo operation)
    {
        var deadline = DateTime.UtcNow.AddSeconds(60);
        while (operation.Status == AsyncStatus.Started)
        {
            if (DateTime.UtcNow > deadline) throw new TimeoutException("Windows OCR timed out.");
            Thread.Sleep(10);
        }
        if (operation.Status != AsyncStatus.Completed)
            throw new InvalidOperationException("Windows operation failed: " + operation.ErrorCode);
    }

    private static T Result<T>(IAsyncOperation<T> operation)
    {
        Wait(operation);
        return operation.GetResults();
    }

    private class TextLine
    {
        public string Text;
        public double Left;
        public double Center;
        public double Height;
    }

    private static string ReadRows(OcrResult result)
    {
        // OCR can return an entire table's left column before its right column.
        // Rejoin fragments at the same vertical position to retain label/value pairs.
        var lines = result.Lines.Where(line => line.Words.Count > 0).Select(line => {
            var top = line.Words.Min(word => word.BoundingRect.Y);
            var bottom = line.Words.Max(word => word.BoundingRect.Y + word.BoundingRect.Height);
            return new TextLine { Text = line.Text,
                Left = line.Words.Min(word => word.BoundingRect.X),
                Center = (top + bottom) / 2, Height = bottom - top };
        }).OrderBy(line => line.Center).ToArray();
        var rows = new List<List<TextLine>>();
        foreach (var line in lines)
        {
            var row = rows.LastOrDefault();
            if (row == null || Math.Abs(line.Center - row[0].Center) >
                Math.Max(6, Math.Min(line.Height, row[0].Height) * 0.5))
            {
                row = new List<TextLine>();
                rows.Add(row);
            }
            row.Add(line);
        }
        return string.Join("\n", rows.Select(row =>
            string.Join(" | ", row.OrderBy(line => line.Left).Select(line => line.Text))));
    }

    private static void Run(string[] args)
    {
        var engine = OcrEngine.TryCreateFromLanguage(new Language("ko"));
        if (engine == null)
            throw new InvalidOperationException("Windows Korean OCR language is not installed.");
        var file = Result(StorageFile.GetFileFromPathAsync(args[0]));
        var document = Result(PdfDocument.LoadFromFileAsync(file));
        var numbers = args.Length > 1 && args[1].Length > 0
            ? args[1].Split(',').Select(int.Parse).ToArray()
            : Enumerable.Range(1, (int)document.PageCount).ToArray();
        var pages = new List<object>();
        foreach (var number in numbers)
        {
            if (number < 1 || number > document.PageCount)
                throw new ArgumentException("Invalid PDF page number.");
            using (var page = document.GetPage((uint)(number - 1)))
            using (var stream = new InMemoryRandomAccessStream())
            {
                var scale = Math.Min(2.5, (OcrEngine.MaxImageDimension - 1) /
                    Math.Max(page.Size.Width, page.Size.Height));
                var options = new PdfPageRenderOptions {
                    DestinationWidth = (uint)Math.Floor(page.Size.Width * scale),
                    DestinationHeight = (uint)Math.Floor(page.Size.Height * scale)
                };
                var render = page.RenderToStreamAsync(stream, options);
                Wait(render);
                render.GetResults();
                stream.Seek(0);
                var decoder = Result(BitmapDecoder.CreateAsync(stream));
                using (var bitmap = Result(decoder.GetSoftwareBitmapAsync()))
                {
                    var result = Result(engine.RecognizeAsync(bitmap));
                    pages.Add(new { page = number,
                        text = ReadRows(result),
                        method = "windows_ocr_ko" });
                }
            }
        }
        var serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
        Console.WriteLine(serializer.Serialize(new { page_count = document.PageCount, pages = pages }));
    }
}
