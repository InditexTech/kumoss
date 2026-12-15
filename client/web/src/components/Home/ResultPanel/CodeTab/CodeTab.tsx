// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { CodeBlock } from "@/components/ui";
import styles from "./CodeTab.module.css";

interface CodeTabProps {
  codeFiles: Record<string, string>;
  newFiles: Set<string>;
  selectedFile: string;
  setSelectedFile: (file: string) => void;
}

export default function CodeTab({
  codeFiles,
  newFiles,
  selectedFile,
  setSelectedFile,
}: CodeTabProps) {

  return (
    <div className={styles.codeView}>
      <CodeBlock
        files={codeFiles}
        newFiles={newFiles}
        activeFile={selectedFile || Object.keys(codeFiles)[0]}
        onFileChange={setSelectedFile}
        showLineNumbers
        height="100%"
      />
    </div>
  );
}
