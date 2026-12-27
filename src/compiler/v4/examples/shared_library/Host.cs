// Calls the plugin.fk library the way a Unity script does. In Unity, put the
// [DllImport] lines in a MonoBehaviour; everything else stays the same.
using System;
using System.Runtime.InteropServices;
using System.Text;

static class Host
{
    // "plugin" finds plugin.dll on Windows and libplugin.so on Linux.
    const string Library = "plugin";

    // Mono and IL2CPP read this by name to let native code call a C# method.
    // Unity's own is AOT.MonoPInvokeCallbackAttribute.
    sealed class MonoPInvokeCallbackAttribute : Attribute { public MonoPInvokeCallbackAttribute(Type type) { } }

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate void Tick(int left);

    [DllImport(Library, CallingConvention = CallingConvention.Cdecl)]
    static extern int add(int a, int b);
    [DllImport(Library, CallingConvention = CallingConvention.Cdecl)]
    static extern float lerp(float from, float to, float amount);
    // C# expects a 4-byte bool unless told otherwise; c_bool is one byte.
    [DllImport(Library, CallingConvention = CallingConvention.Cdecl)]
    [return: MarshalAs(UnmanagedType.I1)]
    static extern bool is_even(int value);
    [DllImport(Library, CallingConvention = CallingConvention.Cdecl)]
    static extern void scale_all([In, Out] float[] values, int count, float by);
    [DllImport(Library, CallingConvention = CallingConvention.Cdecl)]
    static extern int greet(byte[] name, int nameLength, [Out] byte[] output, int capacity);
    [DllImport(Library, CallingConvention = CallingConvention.Cdecl)]
    static extern void count_down(int from, Tick tick);

    static string Greet(string name)
    {
        byte[] input = Encoding.UTF8.GetBytes(name);
        byte[] output = new byte[256];
        int length = greet(input, input.Length, output, output.Length);
        return Encoding.UTF8.GetString(output, 0, Math.Min(length, output.Length));
    }

    static string ticks = "";

    [MonoPInvokeCallback(typeof(Tick))]
    static void OnTick(int left) { ticks += left + " "; }

    static void Main()
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Console.WriteLine("add " + add(40, 2));
        Console.WriteLine("lerp " + (lerp(0f, 10f, 0.25f) == 2.5f));
        Console.WriteLine("is_even " + is_even(4) + " " + is_even(7));
        float[] values = { 1f, 2f, 3f };
        scale_all(values, values.Length, 2f);
        Console.WriteLine("scale_all " + (values[0] == 2f && values[1] == 4f && values[2] == 6f));
        Console.WriteLine(Greet("Mitsurugi é 御剣"));
        Tick tick = OnTick;
        count_down(3, tick);
        GC.KeepAlive(tick);
        Console.WriteLine("count_down " + ticks.Trim());
    }
}
