# encoding: UTF-8
require 'date'
require 'fileutils'
require 'digest'
require 'pathname'
require 'yaml'

Dir.chdir(File.expand_path('..', __dir__))
mode = ARGV.first
abort '用法：ruby scripts/kb.rb build|check' unless %w[build check].include?(mode)
domains = {'work'=>'02_Work','life'=>'03_Life','health'=>'04_Health','exercise'=>'05_Exercise','hobbies'=>'06_Hobbies'}
names = %w[工作 生活 健康 运动 爱好]
labels = domains.keys.zip(names).to_h
tags = %w[current history waiting active blocked completed short-term long-term needs-review needs-confirmation fact preference idea reference]
today = Date.today
errors = []
warnings = []
notes = {}
by_id = {}
hashes = {}
# Respect the same file exclusions as Git, including for untracked notes.
paths = IO.popen(%w[git ls-files --cached --others --exclude-standard -z], &:read).split("\0").uniq
paths.reject! { |p| !File.exist?(p) }
register = '01_Profile/sources.md'
sources = File.file?(register) ? File.read(register).scan(/^\| (S\d+) \|/).flatten : []
paths.each do |p|
  if File.symlink?(p)
    errors << "#{p}：请使用普通文件或相对链接"
    next
  end
  next if p.end_with?('/.gitkeep')
  unless p.end_with?('.md','.rb','.yml','.py') || p == '.gitignore'
    warnings << p
    next
  end
  body = File.read(p, encoding: 'UTF-8')
  unless body.valid_encoding?
    errors << "#{p}：文件编码有误"
    next
  end
  # Report only paths, never matching values.
  secret = /-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-)[a-zA-Z0-9_-]{20,}|AKIA[A-Z0-9]{16}|(?<!\d)\d{17}[\dXx](?!\d)|(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)(?:\d[ -]?){15,18}\d(?!\d)|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/
  warnings << p if body.match?(secret)
  next unless p.end_with?('.md')
  body.scan(/\[[^\]]*\]\(([^)]+)\)/).flatten.each do |link|
    target = link.sub(/#.*/, '')
    next if target.empty? || target.match?(/\A(?:https?:\/\/|mailto:)/)
    file = File.expand_path(target, File.dirname(p))
    next if mode=='build' && file==File.join(Dir.pwd,'INDEX.md')
    errors << "#{p}：相对链接无效 #{link}" unless !target.start_with?('/') && file.start_with?(Dir.pwd+'/') && File.exist?(file)
  end unless mode == 'build' && (p == 'INDEX.md' || p.start_with?('08_Indexes/'))
  next if File.basename(p)=='README.md' || !p.include?('/') || p.start_with?('08_Indexes/','90_Templates/')
  digest = Digest::SHA256.hexdigest(body)
  errors << "#{p}：与 #{hashes[digest]} 重复" if hashes.key?(digest)
  hashes[digest] = p
  fm = body.match(/\A---\r?\n(.*?)\r?\n---(?:\r?\n|\z)/m)
  begin
    m = fm && YAML.safe_load(fm[1], permitted_classes: [Date])
    raise ArgumentError unless m.is_a?(Hash)
  rescue ArgumentError, Psych::Exception
    errors << "#{p}：缺少有效 YAML 元数据"
    next
  end
  bad = []
  id = m['id'].to_s
  bad << 'id' unless id.match?(/\A[a-z][a-z0-9-]*\z/) && !by_id.key?(id)
  bad << 'title' if m['title'].to_s.strip.empty?
  category = m['primary_category']
  folder = p.split('/').first
  inbox = folder == '00_Inbox'
  bad << 'primary_category' unless (inbox && category.nil?) || (domains.key?(category) && (!domains.value?(folder) || domains[category]==folder))
  {'type'=>%w[note profile goal project task log decision reference review], 'status'=>%w[active completed paused archived], 'privacy'=>['private'], 'sensitivity'=>%w[low medium high], 'confidence'=>%w[confirmed sourced inferred unconfirmed]}.each do |key, allowed|
    bad << key unless allowed.include?(m[key])
  end
  bad << 'sensitivity' if (category=='health' || p.start_with?('03_Life/Finance/','03_Life/Relationships/')) && m['sensitivity']!='high'
  %w[as_of updated created review_date].each do |key|
    next if key=='review_date' && !m[key]
    begin
      day = Date.iso8601(m[key].to_s)
      bad << key unless day.iso8601 == m[key].to_s
    rescue ArgumentError
      bad << key
    end
  end
  {'tags'=>tags,'secondary_categories'=>domains.keys-[category],'source'=>sources}.each do |key, allowed|
    items = m[key]
    bad << key unless items.is_a?(Array) && (items-allowed).empty? && (key!='source' || !items.empty?)
  end
  bad << 'related' unless m['related'].is_a?(Array)
  errors << "#{p}：检查 #{bad.join(', ')}" unless bad.empty?
  notes[p] = m
  by_id[id] = p
end
incoming = []
notes.each do |p,m|
  Array(m['related']).each do |id|
    errors << "#{p}：关联 ID 无效 #{id}" unless by_id.key?(id) && id != m['id']
    incoming << id
  end
end
abort errors.join("\n") unless errors.empty?
generated = {}
def listing(items)
  return '暂无条目。' if items.empty?
  items.map { |p,m| "- [#{m['title']}](../#{p}) · #{m['updated']}" }.join("\n")
end
def page(title, body)
  "# #{title}\n\n#{body}\n"
end
sections = {}
active = notes.select { |_,m| m['status']=='active' }
domains.each_key { |key| sections[key] = [labels[key], notes.select { |_,m| m['primary_category']==key && m['status']!='archived' }] }
sections['goals'] = ['当前目标',active.select { |_,m| m['type']=='goal' }]
sections['projects'] = ['活跃项目',active.select { |_,m| m['type']=='project' }]
sections['recent'] = ['最近更新',notes.sort_by { |p,m| [-Date.iso8601(m['updated'].to_s).jd,p] }]
sections['unconfirmed'] = ['待确认',notes.select { |_,m| %w[unconfirmed inferred].include?(m['confidence']) }]
sections['review'] = ['待复盘',active.select { |_,m| m['tags'].include?('needs-review') || (m['review_date'] && Date.iso8601(m['review_date'].to_s)<=today) }]
sections['orphan'] = ['无关联笔记',notes.select { |_,m| m['related'].empty? && !incoming.include?(m['id']) }]
sections['inbox'] = ['待分类',notes.select { |p,_| p.start_with?('00_Inbox/') }]
links = []
sections.each do |key,(title,items)|
  path = "08_Indexes/#{key}.md"
  body = listing(items)
  body = "[分类目录](../#{domains[key]}/README.md)\n\n"+body if domains.key?(key)
  generated[path] = page(title,body)
  links << "- [#{title}](#{path})（#{items.size}）"
end
path = '08_Indexes/sensitivity.md'
high = notes.count { |_,m| m['sensitivity']=='high' }
generated[path] = page('敏感信息检查', "高敏条目 #{high} 篇。常见敏感格式或未识别文件类型命中 #{warnings.size} 个文件。\n\n范围为本仓库 Git 已跟踪及未忽略文件。命中项只在本地终端显示路径。语义、图片及历史版本需人工核对。")
links << "- [敏感信息检查](#{path})"
profile_links = {'关于我'=>'me', '当前状态'=>'current-context', '来源'=>'sources', '待回答的问题'=>'open-questions'}.map do |label, slug|
  target = "01_Profile/#{slug}.md"
  "[#{label}](#{target})" if File.file?(target)
end.compact
navigation = [profile_links.join(' · '), links.join("\n")].reject(&:empty?)
generated['INDEX.md'] = page('总索引', navigation.join("\n\n"))
generated.each do |path,body|
  if mode=='build'
    FileUtils.mkdir_p(File.dirname(path))
    File.write(path,body)
  elsif notes.empty? && !File.exist?(path)
    next
  elsif !File.file?(path) || File.read(path)!=body
    errors << "#{path}：需要重新生成索引"
  end
end
warnings.each { |p| errors << "#{p}：需核对敏感格式或文件类型" }
abort errors.join("\n") unless errors.empty?
puts "校验通过。#{notes.size} 篇条目，#{generated.size} 份索引与报告。"
