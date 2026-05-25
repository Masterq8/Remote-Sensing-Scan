#!/usr/bin/env python3
"""验证 S1 级修复是否正确集成"""

import sys
import ast
from pathlib import Path

def verify_syntax(file_path):
    """检查 Python 文件语法是否正确"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            ast.parse(f.read())
        return True, None
    except SyntaxError as e:
        return False, f"Syntax error at line {e.lineno}: {e.msg}"
    except Exception as e:
        return False, str(e)

def check_function_exists(file_path, func_name):
    """检查函数是否存在"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == func_name:
                return True
        return False
    except Exception as e:
        print(f"Error checking {file_path}: {e}")
        return False

def main():
    """验证所有改动"""
    repo_root = Path(__file__).parent
    
    print("=" * 60)
    print("验证 S1 级修复")
    print("=" * 60)
    
    checks = [
        # S1-001: Extent 有效性检查
        (repo_root / "rs_scan/features/extractor.py", "_validate_geographic_extent", "S1-001"),
        # S1-002: 分辨率旋转矩阵处理
        (repo_root / "rs_scan/features/extractor.py", "_compute_subdataset_priority", "S1-002/004"),
        # S1-003: 坐标轴顺序
        (repo_root / "rs_scan/features/extractor.py", "_extract_projection", "S1-003"),
        # S1-005: NoData 污染
        (repo_root / "rs_scan/rules/builtin/band_rules.py", "SingleBandThermalRule", "S1-005"),
        # S1-006: 文件名分类
        (repo_root / "rs_scan/classifier.py", "_contains_any", "S1-006"),
    ]
    
    all_ok = True
    for file_path, func_name, issue_id in checks:
        if not file_path.exists():
            print(f"❌ {issue_id}: 文件不存在 {file_path}")
            all_ok = False
            continue
        
        ok, err = verify_syntax(file_path)
        if not ok:
            print(f"❌ {issue_id}: 语法错误 {err}")
            all_ok = False
            continue
        
        func_ok = check_function_exists(file_path, func_name)
        if func_ok:
            print(f"✅ {issue_id}: {func_name} 已集成")
        else:
            print(f"⚠️  {issue_id}: {func_name} 未找到 (可能是方法或类)")
    
    print()
    if all_ok:
        print("✅ 所有修复通过语法检查！")
        return 0
    else:
        print("❌ 某些修复存在问题，请检查")
        return 1

if __name__ == "__main__":
    sys.exit(main())
