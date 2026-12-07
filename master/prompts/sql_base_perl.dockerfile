FROM perl:5.40
RUN cpanm -n DBD::SQLite HTTP::Daemon && perl -MDBD::SQLite -MHTTP::Daemon -MHTTP::Status -MJSON::PP -e1 && mkdir -p /deps && chmod -R a+rwX /deps
