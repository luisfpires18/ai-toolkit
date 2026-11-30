// Engine smoke test for the Blender toolkit, run in batch mode by asset/engines/smoke.py:
//   Unity -batchmode -nographics -projectPath <fixture project> -executeMethod ToolkitSmoke.Run -quit
// Reads Assets/Fixture (the FBX files and textures.json), reports what Unity imported as JSON to the path in the
// SMOKE_OUT environment variable. It reports facts only; asset/engines/compare.py decides pass or fail.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;

public static class ToolkitSmoke
{
    const string Folder = "Assets/Fixture";

    public static void Run()
    {
        var output = Environment.GetEnvironmentVariable("SMOKE_OUT");
        var report = new Dictionary<string, object>
        {
            ["engine"] = "unity",
            ["version"] = Application.unityVersion,
        };
        try
        {
            AssetDatabase.Refresh(ImportAssetOptions.ForceUpdate);
            var models = new Dictionary<string, object>();
            foreach (var path in Directory.GetFiles(Folder, "*.fbx"))
                models[Path.GetFileName(path)] = Model(path.Replace('\\', '/'));
            report["models"] = models;
            report["textures"] = Textures();
            report["urp"] = Urp();
            report["playback"] = ToolkitPlayback.Humanoid(Folder);
        }
        catch (Exception error)
        {
            report["error"] = error.ToString();
        }
        File.WriteAllText(output, Json(report));
    }

    static Dictionary<string, object> Model(string path)
    {
        var root = AssetDatabase.LoadAssetAtPath<GameObject>(path);
        var result = new Dictionary<string, object>();
        var meshes = new List<object>();
        foreach (var renderer in root.GetComponentsInChildren<Renderer>(true))
        {
            Mesh mesh = renderer is SkinnedMeshRenderer skinned ? skinned.sharedMesh
                : renderer.GetComponent<MeshFilter>()?.sharedMesh;
            if (mesh == null) continue;
            var t = renderer.transform;
            var materials = renderer.sharedMaterials.Select(m => m ? m.name : null).ToArray();
            var centres = new Dictionary<string, object>();
            for (int i = 0; i < mesh.subMeshCount && i < materials.Length; i++)
                centres[materials[i] ?? i.ToString()] = V(t.TransformPoint(mesh.GetSubMesh(i).bounds.center));
            var vertices = mesh.vertices; var normals = mesh.normals; var triangles = mesh.triangles;
            int along = 0, against = 0;
            for (int i = 0; i + 2 < triangles.Length; i += 3)
            {
                Vector3 a = vertices[triangles[i]], b = vertices[triangles[i + 1]], c = vertices[triangles[i + 2]];
                var face = Vector3.Cross(b - a, c - a);
                if (face.sqrMagnitude < 1e-20f || normals.Length == 0) continue;
                var n = normals[triangles[i]] + normals[triangles[i + 1]] + normals[triangles[i + 2]];
                if (Vector3.Dot(face, n) >= 0) along++; else against++;
            }
            var size = Vector3.Scale(mesh.bounds.size, t.lossyScale);
            var entry = new Dictionary<string, object>
            {
                ["name"] = renderer.name,
                ["triangles"] = triangles.Length / 3,
                ["materials"] = materials,
                ["size"] = V(size),
                ["rotation"] = V(t.localEulerAngles),
                ["scale"] = V(t.lossyScale),
                ["centres"] = centres,
                ["normals_along_winding"] = along,
                ["normals_against_winding"] = against,
            };
            if (renderer is SkinnedMeshRenderer s) entry["bones"] = s.bones.Length;
            meshes.Add(entry);
        }
        result["meshes"] = meshes;
        var group = root.GetComponent<LODGroup>();
        result["lod_group"] = group ? group.lodCount : 0;
        result["clips"] = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>()
            .Where(c => !c.name.StartsWith("__preview__")).Select(c => c.name).OrderBy(n => n).ToArray();
        return result;
    }

    // textures.json: {"file.png": {"kind": "normal", "unity": {"textureType": "NormalMap", "sRGBTexture": false}}}
    static Dictionary<string, object> Textures()
    {
        var result = new Dictionary<string, object>();
        var spec = Path.Combine(Folder, "textures.json");
        if (!File.Exists(spec)) return result;
        foreach (var item in ParseSettings(File.ReadAllText(spec)))
        {
            var path = $"{Folder}/{item.Key}";
            var importer = (TextureImporter)AssetImporter.GetAtPath(path);
            if (importer == null) { result[item.Key] = "not imported"; continue; }
            foreach (var setting in item.Value)
            {
                if (setting.Key == "textureType")
                    importer.textureType = (TextureImporterType)Enum.Parse(typeof(TextureImporterType), setting.Value);
                else if (setting.Key == "sRGBTexture") importer.sRGBTexture = setting.Value == "true";
                else if (setting.Key == "alphaSource")
                    importer.alphaSource = (TextureImporterAlphaSource)Enum.Parse(typeof(TextureImporterAlphaSource),
                                                                                  setting.Value);
            }
            importer.SaveAndReimport();
            var back = (TextureImporter)AssetImporter.GetAtPath(path);
            result[item.Key] = new Dictionary<string, object>
            {
                ["textureType"] = back.textureType.ToString(),
                ["sRGBTexture"] = back.sRGBTexture,
                ["alphaSource"] = back.alphaSource.ToString(),
            };
        }
        return result;
    }

    static Dictionary<string, object> Urp()
    {
        var result = new Dictionary<string, object>();
        var type = Type.GetType("UnityEngine.Rendering.Universal.UniversalRenderPipelineAsset, Unity.RenderPipelines.Universal.Runtime");
        if (type == null) { result["available"] = false; return result; }
        result["available"] = true;
        var asset = (RenderPipelineAsset)type.GetMethod("Create", new Type[0])?.Invoke(null, null)
                    ?? (RenderPipelineAsset)ScriptableObject.CreateInstance(type);
        AssetDatabase.CreateAsset(asset, "Assets/SmokeURP.asset");
        GraphicsSettings.defaultRenderPipeline = asset;
        result["pipeline"] = GraphicsSettings.currentRenderPipeline ? GraphicsSettings.currentRenderPipeline.GetType().Name : null;
        var shader = Shader.Find("Universal Render Pipeline/Lit");
        result["lit_shader"] = shader ? shader.name : null;
        if (shader == null) return result;
        var material = new Material(shader) { name = "SmokeLit" };
        var slots = new Dictionary<string, string> { ["_BaseMap"] = "base_color", ["_BumpMap"] = "normal",
                                                      ["_MetallicGlossMap"] = "metallic_smoothness" };
        var spec = Path.Combine(Folder, "textures.json");
        var kinds = File.Exists(spec) ? ParseKinds(File.ReadAllText(spec)) : new Dictionary<string, string>();
        foreach (var slot in slots)
        {
            var file = kinds.FirstOrDefault(k => k.Value == slot.Value).Key;
            if (file == null) continue;
            material.SetTexture(slot.Key, AssetDatabase.LoadAssetAtPath<Texture2D>($"{Folder}/{file}"));
        }
        material.EnableKeyword("_NORMALMAP");
        material.EnableKeyword("_METALLICSPECGLOSSMAP");
        AssetDatabase.CreateAsset(material, "Assets/SmokeLit.mat");
        AssetDatabase.SaveAssets();
        var back = AssetDatabase.LoadAssetAtPath<Material>("Assets/SmokeLit.mat");
        var assigned = new Dictionary<string, object>();
        foreach (var slot in slots.Keys)
            assigned[slot] = back.GetTexture(slot) ? back.GetTexture(slot).name : null;
        result["material_shader"] = back.shader.name;
        result["slots"] = assigned;
        result["keywords"] = back.shaderKeywords.OrderBy(k => k).ToArray();
        return result;
    }

    // A tiny reader for textures.json, which smoke.py writes with flat string, bool or number values.
    static Dictionary<string, Dictionary<string, string>> ParseSettings(string text)
    {
        var result = new Dictionary<string, Dictionary<string, string>>();
        foreach (var block in Blocks(text))
        {
            var unity = block.Value.IndexOf("\"unity\"", StringComparison.Ordinal);
            var settings = new Dictionary<string, string>();
            if (unity >= 0)
            {
                var start = block.Value.IndexOf('{', unity); var end = block.Value.IndexOf('}', start);
                foreach (var pair in block.Value.Substring(start + 1, end - start - 1).Split(','))
                {
                    var kv = pair.Split(':');
                    if (kv.Length == 2) settings[kv[0].Trim().Trim('"')] = kv[1].Trim().Trim('"');
                }
            }
            result[block.Key] = settings;
        }
        return result;
    }

    static Dictionary<string, string> ParseKinds(string text)
    {
        var result = new Dictionary<string, string>();
        foreach (var block in Blocks(text))
        {
            var at = block.Value.IndexOf("\"kind\"", StringComparison.Ordinal);
            var quote = block.Value.IndexOf('"', block.Value.IndexOf(':', at) + 1);
            result[block.Key] = block.Value.Substring(quote + 1, block.Value.IndexOf('"', quote + 1) - quote - 1);
        }
        return result;
    }

    static IEnumerable<KeyValuePair<string, string>> Blocks(string text)
    {
        int i = text.IndexOf('{') + 1;
        while (true)
        {
            int keyStart = text.IndexOf('"', i); if (keyStart < 0) yield break;
            int keyEnd = text.IndexOf('"', keyStart + 1);
            int open = text.IndexOf('{', keyEnd); if (open < 0) yield break;
            int depth = 0, close = open;
            for (; close < text.Length; close++)
            {
                if (text[close] == '{') depth++;
                if (text[close] == '}' && --depth == 0) break;
            }
            yield return new KeyValuePair<string, string>(text.Substring(keyStart + 1, keyEnd - keyStart - 1),
                                                          text.Substring(open, close - open + 1));
            i = close + 1;
        }
    }

    static float[] V(Vector3 v) => new[] { v.x, v.y, v.z };

    static string Json(object value)
    {
        switch (value)
        {
            case null: return "null";
            case string s: return "\"" + s.Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\n", "\\n").Replace("\r", "") + "\"";
            case bool b: return b ? "true" : "false";
            case float f: return f.ToString("R", CultureInfo.InvariantCulture);
            case int n: return n.ToString(CultureInfo.InvariantCulture);
            case IDictionary<string, object> d:
                return "{" + string.Join(", ", d.Select(kv => Json(kv.Key) + ": " + Json(kv.Value))) + "}";
            case System.Collections.IEnumerable e:
                var parts = new List<string>();
                foreach (var item in e) parts.Add(Json(item));
                return "[" + string.Join(", ", parts) + "]";
            default: return Json(value.ToString());
        }
    }
}
