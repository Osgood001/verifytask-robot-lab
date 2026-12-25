using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using Windows.Foundation;
using Windows.Media.Capture;
using Windows.Media.Capture.Frames;
using Windows.Media.MediaProperties;
using Windows.Graphics.Imaging;
using Windows.Storage.Streams;

public static class A320Preview {
    static void WaitForResult(IAsyncInfo op) {
        var deadline = DateTime.UtcNow.AddSeconds(8);
        while (op.Status == AsyncStatus.Started) {
            if (DateTime.UtcNow > deadline) {op.Cancel(); throw new TimeoutException("A320 timeout");}
            Thread.Sleep(3);
        }
        if (op.Status == AsyncStatus.Error) throw op.ErrorCode;
        if (op.Status == AsyncStatus.Canceled) throw new OperationCanceledException();
    }
    static T Finish<T>(IAsyncOperation<T> op) {
        WaitForResult(op);
        return op.GetResults();
    }
    static void Finish(IAsyncAction op) {
        WaitForResult(op);
        op.GetResults();
    }
    static byte[] Jpeg(SoftwareBitmap bitmap) {
        using(var stream = new InMemoryRandomAccessStream()) {
            var encoder = Finish(BitmapEncoder.CreateAsync(BitmapEncoder.JpegEncoderId, stream));
            encoder.SetSoftwareBitmap(bitmap);
            if (bitmap.PixelWidth > 960) {
                encoder.BitmapTransform.ScaledWidth = 960;
                encoder.BitmapTransform.ScaledHeight = (uint)(960 * bitmap.PixelHeight / bitmap.PixelWidth);
            }
            Finish(encoder.FlushAsync());
            stream.Seek(0);
            byte[] data = new byte[checked((int)stream.Size)];
            using (var reader = new DataReader(stream.GetInputStreamAt(0))) {
                Finish<uint>(reader.LoadAsync((uint)data.Length));
                reader.ReadBytes(data);
            }
            return data;
        }
    }
    public static void Run(int count) {
        var groups = Finish(MediaFrameSourceGroup.FindAllAsync());
        var group = groups.Single(g => g.DisplayName == "A320" && g.SourceInfos.Any(i =>
            i.SourceKind == MediaFrameSourceKind.Color && i.DeviceInformation != null &&
            i.DeviceInformation.Id.IndexOf("vid_3707&pid_a320", StringComparison.OrdinalIgnoreCase) >= 0));
        using (var capture = new MediaCapture()) {
            Finish(capture.InitializeAsync(new MediaCaptureInitializationSettings {
                SourceGroup = group, SharingMode = MediaCaptureSharingMode.SharedReadOnly,
                MemoryPreference = MediaCaptureMemoryPreference.Cpu, StreamingCaptureMode = StreamingCaptureMode.Video
            }));
            var source = capture.FrameSources.Values.First(x => x.Info.SourceKind == MediaFrameSourceKind.Color);
            using (var reader = Finish(capture.CreateFrameReaderAsync(source, MediaEncodingSubtypes.Bgra8))) {
                reader.AcquisitionMode = MediaFrameReaderAcquisitionMode.Realtime;
                var status = Finish(reader.StartAsync());
                if (status != MediaFrameReaderStartStatus.Success) throw new Exception(status.ToString());
                try {
                    var output = new BinaryWriter(Console.OpenStandardOutput());
                    Thread.Sleep(500);
                    var last = DateTime.UtcNow;
                    int sent=0;
                    while (count <= 0 || sent < count) {
                        if ((DateTime.UtcNow-last).TotalSeconds > 6) throw new TimeoutException("No fresh A320 frames");
                        Thread.Sleep(100);
                        using (var frame=reader.TryAcquireLatestFrame()) {
                            if(frame == null || frame.VideoMediaFrame == null) continue;
                            using(var bitmap=frame.VideoMediaFrame.SoftwareBitmap) {
                                if (bitmap == null) continue;
                                long stamp = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                                var bytes = Jpeg(bitmap);
                                output.Write(IPAddress.HostToNetworkOrder(bytes.Length));
                                output.Write(IPAddress.HostToNetworkOrder(stamp));
                                output.Write(bytes);
                                output.Flush();
                                sent++;
                                last = DateTime.UtcNow;
                            }
                        }
                    }
                } finally { Finish(reader.StopAsync()); }
            }
        }
    }
    public static int Main(string[] args) {
        try {
            int count = args.Length == 0 ? 1 : int.Parse(args[0]);
            Run(count);
            return 0;
        } catch (Exception e) {
            Console.Error.WriteLine(e.GetBaseException().Message);
            return 1;
        }
    }
}
