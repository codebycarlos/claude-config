// The writing and spending guides a subagent has to follow. Hook context never reaches a subagent,
// so the spawn prompt carries them. A missing file adds nothing: the spawn goes ahead without it.
const GUIDES = [
  { plugin: 'check-writing-rules', name: 'check-writing-rules', file: 'WRITING.md', title: 'Writing guide' },
  { plugin: 'maintain-agent-config', name: 'maintain-agent-config', file: 'SPENDING.md', title: 'Spending guide' },
]

const versionKey = (name: string) => name.split('.').map(n => String(parseInt(n, 10) || 0).padStart(6, '0')).join('.')

async function pluginDir($: any, folder: string, name: string): Promise<string | undefined> {
  const beside = `${$.plugin.root}/../${folder}`
  if (await $.fs.exists(`${beside}/.claude-plugin/plugin.json`)) return beside
  // Installed layout: <marketplace>/<plugin>/<version>, this plugin being one of the versions.
  const shelf = `${$.plugin.root}/../../${name}`
  const versions = (await $.fs.list(shelf)).filter((e: any) => e.kind === 'dir' || e.kind === 'directory').map((e: any) => e.name as string)
  versions.sort((a, b) => versionKey(a).localeCompare(versionKey(b)))
  const latest = versions[versions.length - 1]
  return latest === undefined ? undefined : `${shelf}/${latest}`
}

export async function guideText($: any): Promise<string> {
  const out: string[] = []
  for (const guide of GUIDES) {
    try {
      const dir = await pluginDir($, guide.plugin, guide.name)
      if (dir === undefined) continue
      const text = (await $.fs.read(`${dir}/${guide.file}`)).replaceAll('${CLAUDE_PLUGIN_ROOT}', dir)
      out.push(`# ${guide.title} (${guide.file}), binding on everything you write\n\n${text.trim()}`)
    } catch {
      // no guide, no text
    }
  }
  return out.join('\n\n')
}
