require 'rouge'

module Rouge
  module Lexers
    class ErgoApi < RegexLexer
      tag 'ergo-api'

      NAME = /[[:alpha:]_][[:alnum:]_.-]*/
      BACKTICK_TEXT = /`(?:\\[\\`]|[^`\\\r\n])*`/
      JSON_STRING = /"(?:[^"\\\x00-\x1f]|\\(?:["\\\/bfnrt]|u[0-9a-fA-F]{4}))*"/
      PRIMITIVE = /(?:String|Number|Boolean|Binary|Object)(?::#{NAME})?(?![[:alnum:]_.-])/
      TYPE_MEMBERS = /#{NAME}(?:[ \t]*\|[ \t]*#{NAME})*/
      URL_SCHEME = /[A-Za-z][A-Za-z0-9+.-]*/
      URL = %r{#{URL_SCHEME}://[^\s"&]*}
      COMMENT_START = %r{(?<![^ \t\n])//}
      TEXT_PART = /"(?:\\.|[^"\\\r\n])*(?:"|\\?(?=\r?$))|(?!#{COMMENT_START})[^\r\n]/
      COMMENTABLE_TEXT = /(?:#{TEXT_PART})*/
      MEMBER_LAYOUT = %r{[ \t\r\n]*(?://[^\n]*\n[ \t\r\n]*)*}
      SUM_START = /<(?=#{MEMBER_LAYOUT}#{NAME}#{MEMBER_LAYOUT}\|)/
      SECTION_END = %r{(?=[ \t]*\r?$|[ \t]+//)}
      STATUS = /[0-9]{3}(?:[ \t]*,[ \t]*[0-9]{3})*(?=[ \t]|\r?$)/
      RULE_PATH = %r!/(?:[^\s?{"]|\{[^}\n]*\})*!
      RULE_TARGET = %r{(?:(?i:https?)://[^\s/?\#{}"]+(?:#{RULE_PATH})?|(?!#{COMMENT_START})#{RULE_PATH})}
      RULES_HEADING = /(?:Model|Endpoint|API)[ \t]+Rules:/

      # StringScanner в Rouge проверяет регулярное выражение от текущей позиции.
      # Для слэшей в начале совпадения разделитель ищем в исходной строке.
      state :comment do
        rule(%r{//}) do |stream|
          start = stream.pos - 2
          if start.zero? || [9, 10, 32].include?(stream.string.getbyte(start - 1))
            token Comment::Single, '//' + stream.scan(/[^\n]*/)
            pop! if state.name == :path
          else
            token Text, '//'
          end
        end
      end

      state :root do
        rule(/^([ \t]*)(#{RULES_HEADING})([ \t]*)/) do
          groups Text, Keyword, Text
          push :rules_heading
        end
        rule(/^([ \t]*)(Endpoint)([ \t]+)(?:(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|TRACE|QUERY)([ \t]+))?(#{URL_SCHEME}:\/\/|(?!#{COMMENT_START})\/)/) do
          groups Text, Keyword, Text, Name::Function, Text, Literal::String
          push :path
        end
        rule(/^([ \t]*)(Model)([ \t]+)(#{NAME})([ \t]*)(=)/) do
          groups Text, Keyword, Text, Name::Class, Text, Operator
        end
        rule(/[ \t]*-[ \t]+#{COMMENTABLE_TEXT}/, Text)
        mixin :comment
        rule(/([ \t]*)(Body:)#{SECTION_END}([ \t]*)/) do
          groups Text, Keyword, Text
          push :body
        end
        rule(/([ \t]*)(Headers:)#{SECTION_END}([ \t]*)/) do
          groups Text, Keyword, Text
          push :headers
        end
        rule(/^([ \t]*)((?!#{SUM_START})[<>])#{SECTION_END}([ \t]*)/) do
          groups Text, Operator, Text
        end
        rule(/([ \t]*)(#{STATUS})/) do
          groups Text, Literal::Number::Integer
        end
        rule(%r{multipart/form-data#{SECTION_END}}, Keyword, :multipart)
        rule(/^([ \t]*)(#{NAME})(:)([ \t]+)(\{)/) do
          groups Text, Name::Attribute, Punctuation, Text, Punctuation
        end
        rule(/(#{NAME})(=)(#{URL}|[^\s&{}#]+)/) do
          groups Name::Attribute, Operator, Literal::String
        end
        rule(URL, Literal::String)
        rule(/(#{NAME})(?==\{|:[ \t])/, Name::Attribute)
        rule(/(?!"")#{JSON_STRING}/, Literal::String::Double)
        rule(/"(?:\\.|[^"\\\n])*"/, Error)
        mixin :types
      end

      state :rules_boundary do
        rule(/^(?=[ \t]*(?:#{RULES_HEADING}|Model[ \t]+#{NAME}[ \t]*=))/) { pop! }
        rule(%r!^(?=[ \t]*Endpoint[ \t]+(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|TRACE|QUERY)[ \t]+#{RULE_TARGET}(?:\?[^\n]*)?#{SECTION_END})!) { pop! }
      end

      state :rules_heading do
        mixin :rules_boundary
        rule(/^(?:-|[0-9]{1,9}[.)]) [^\n]*/) do
          token Text
          goto :rules
        end
        mixin :comment
        rule(/[ \t]+|\n|./, Text)
      end

      state :rules do
        mixin :rules_boundary
        rule(/[^\n]+|\n/, Text)
      end

      state :headers do
        rule(/(?=[ \t]*(?:Body:#{SECTION_END}|#{STATUS}|#{RULES_HEADING}|[<>]#{SECTION_END}))/) { pop! }
        rule(/([ \t]*)(#{NAME})([ \t]+)(?=:)/) do
          groups Text, Name::Attribute, Error
        end
        rule(/([ \t]*)(#{NAME})(:)([ \t]*)(\{)/) do
          groups Text, Name::Attribute, Punctuation, Text, Punctuation
          push :header_type
        end
        rule(/([ \t]*)(#{NAME})(:)([ \t]*)(#{BACKTICK_TEXT})#{SECTION_END}/) do
          groups Text, Name::Attribute, Punctuation, Text, Literal::String::Backtick
        end
        rule(/([ \t]*)(#{NAME})(:)([ \t]*)(`[^\n]*)/) do
          groups Text, Name::Attribute, Punctuation, Text, Error
        end
        rule(/([ \t]*)(#{NAME})(:)([ \t]*)((?![\s{`])#{COMMENTABLE_TEXT})/) do
          groups Text, Name::Attribute, Punctuation, Text, Literal::String
        end
        mixin :root
      end

      state :header_type do
        rule(/\{/, Punctuation, :header_type)
        rule(/\}/, Punctuation, :pop!)
        rule(/(?!"")#{JSON_STRING}/, Literal::String::Double)
        rule(/"(?:\\.|[^"\\\n])*"/, Error)
        mixin :comment
        mixin :types
      end

      state :body do
        mixin :comment
        rule(/[ \t\r\n]+/, Text)
        mixin :body_value
        # Объекты, типы, специальные формы и начало следующей секции обрабатывает root.
        rule(/(?=[{<>\[]|Enum\b|multipart\/form-data#{SECTION_END}|#{RULES_HEADING})/) { pop! }
        rule(/[^\n]+/, Error, :pop!)
      end

      state :multipart do
        rule(/^(?=[ \t]*(?:[<>]#{SECTION_END}|#{RULES_HEADING}|Endpoint |Model ))/) { pop! }
        rule(/([ \t]*)(#{NAME})([ \t]*)(:)([ \t]*)/) do
          groups Text, Name::Attribute, Text, Punctuation, Text
          push :part_value
        end
        mixin :root
      end

      state :part_value do
        mixin :body_value
        rule(/["0-9a-z+.\-][^\n]*/, Error, :pop!)
        rule(//) { pop! }
      end

      state :body_value do
        rule(/(?:true|false|null)(?=[ \t]*(?:\/\/|\r?$))/, Keyword::Constant, :pop!)
        rule(/-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?(?=[ \t]*(?:\/\/|\r?$))/, Literal::Number, :pop!)
        rule(/#{JSON_STRING}(?=[ \t]*(?:\/\/|\r?$))/, Literal::String::Double, :pop!)
        rule(PRIMITIVE, Keyword::Type, :pop!)
        rule(/(?=#{NAME}(?:[ \t]*\?)?#{SECTION_END})/) { pop! }
      end

      state :path do
        # Отдельное состояние сохраняет двойные слэши внутри шаблона пути.
        mixin :comment
        rule(/[ \t]+/, Text)
        rule(/\n/, Text, :pop!)
        rule(/(\{)([ \t]*)(#{NAME})([ \t]*)(=)/) do
          groups Punctuation, Text, Name::Attribute, Text, Operator
          push :path_parameter
        end
        rule(/\?/, Operator, :pop!)
        rule(/"/, Error)
        rule(/[^\s{?"]+/, Literal::String)
        rule(/./, Literal::String)
      end

      state :path_parameter do
        rule(/\}/, Punctuation, :pop!)
        # Если параметр не закрыт, состояние :path обработает перевод строки.
        rule(/(?=\n)/, Text, :pop!)
        mixin :types
      end

      state :sum_items do
        rule(NAME, Name::Class)
        rule(/>/, Name::Class, :pop!)
        mixin :member_separators
      end

      state :enum_items do
        rule(/([ \t]*)(#{NAME})(?=[ \t]*(?:\||>|$|\/\/))/) do
          groups Text, Name::Constant
        end
        rule(/([ \t]*)(>)/) do
          groups Text, Name::Constant
          pop!
        end
        mixin :member_separators
      end

      state :member_separators do
        rule(/\|/, Operator)
        mixin :comment
        rule(/[ \t]+|\n/, Text)
        rule(//) { pop! }
      end

      state :types do
        rule(/(Enum)([ \t]*)(<[ \t]*#{TYPE_MEMBERS}[ \t]*>)/) do
          groups Keyword, Text, Name::Constant
        end
        rule(/(Enum)([ \t]*)(<)/) do
          groups Keyword, Text, Name::Constant
          push :enum_items
        end
        rule(/<[ \t]*#{NAME}[ \t]*>/, Error)
        rule(/<[ \t]*#{TYPE_MEMBERS}[ \t]*>/, Name::Class)
        rule(SUM_START, Name::Class, :sum_items)
        rule(PRIMITIVE, Keyword::Type)
        rule(/none(?![[:alnum:]_.-])/, Keyword::Constant)
        rule(NAME, Name::Class)
        rule(/[?=|&]/, Operator)
        rule(/[{}\[\]:,]/, Punctuation)
        rule(/[ \t]+|\n|./, Text)
      end
    end
  end
end
